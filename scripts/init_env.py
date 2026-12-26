#!/usr/bin/env python3
"""로컬 실행에 쓸 비밀번호와 S3 접근 키를 만든다. 이미 있는 값은 바꾸지 않고 빠진 것만 더한다. 실행: python3 scripts/init_env.py"""
import base64
import json
import os
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUCKETS = ("lake-raw", "lake-quarantine", "lake-refined", "lake-pii")
PASSWORDS = ("ORACLE_ADMIN", "LMS_ADMIN", "SERVICE_ADMIN", "ORACLE_READER", "LMS_READER", "OPS", "PUBLISHER", "APP_USER", "NEON_APP_USER", "SSO_USER", "CAREER",
             "CAREER_API_GAON", "CAREER_API_NURI")
# 작업마다 필요한 버킷만 허용한다 (데이터 설계서 5장)
IDENTITIES = {
    "COLLECTOR": ["Read:lake-raw", "List:lake-raw", "Write:lake-raw"],
    "REFINER": ["Read:lake-raw", "List:lake-raw"]
    + [f"{action}:{b}" for b in BUCKETS[1:] for action in ("Read", "List", "Write")],
    "AGGREGATOR": ["Read:lake-refined", "List:lake-refined"],
    "PUBLISHER": [f"{action}:{b}" for b in BUCKETS[1:] for action in ("Read", "List")],
    "ADMIN": ["Admin"],
}


def main():
    root_env()
    web_env()
    career_env()


def career_env():
    """취업관리 시스템(Laravel)의 설정. 세션을 암호화할 키와 DB 비밀번호"""
    path = ROOT / "career" / ".env"
    if path.exists():
        return
    env = dict(line.split("=", 1) for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines() if "=" in line)
    key = base64.b64encode(secrets.token_bytes(32)).decode()
    write(path, f"APP_KEY=base64:{key}\nDB_PORT={env.get('LMS_PORT', 5433)}\nDB_PASSWORD={env['CAREER_PASSWORD']}\n", 0o600)
    print("만들었습니다: career/.env")


def web_env():
    """화면이 읽는 설정. 앱 계정의 접속 주소와 서명 키, 로그인 서버에서 돌아올 주소, 올린 엑셀을 둘 폴더(저장소에서의 위치)만 준다"""
    path, more = ROOT / "web" / ".env.local", {"APP_URL": "http://localhost:3000", "INDUSTRY_INBOX": ".local/inbox"}
    if path.exists():
        for name, value in more.items():                    # 그 기능을 만들기 전의 파일
            text = path.read_text(encoding="utf-8")
            if f"{name}=" not in text:
                path.write_text(f"{text.rstrip()}\n{name}={value}\n", encoding="utf-8")
                print(f"더했습니다: web/.env.local의 {name}")
        return
    env = dict(line.split("=", 1) for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines() if "=" in line)
    url = f"postgresql://app_user:{env['APP_USER_PASSWORD']}@127.0.0.1:{env.get('SERVICE_PORT', 5434)}/svc"
    write(path, f"DATABASE_URL={url}\nSESSION_SECRET={secrets.token_hex(32)}\nDEMO_LOGIN=1\n" + "".join(f"{k}={v}\n" for k, v in more.items()), 0o600)
    print("만들었습니다: web/.env.local")


def root_env():
    env_file, s3_file = ROOT / ".env", ROOT / ".local" / "s3.json"
    if env_file.exists() != s3_file.exists():
        sys.exit(".env와 .local/s3.json 중 하나만 있어 바꾸지 않았습니다. 새로 만들려면 데이터 볼륨과 함께 지우세요.")
    if env_file.exists():
        add_missing(env_file, s3_file)
        return
    env = {f"{name}_PASSWORD": password() for name in PASSWORDS}
    env["STUDENT_KEY_SECRET"] = secrets.token_hex(32)      # 가명 키용. 바꾸면 모든 student_key가 바뀐다
    identities = []
    for name, actions in IDENTITIES.items():
        identities.append(identity(name, actions, env))
    s3_file.parent.mkdir(mode=0o700, exist_ok=True)
    s3_file.parent.chmod(0o700)
    write(s3_file, json.dumps({"identities": identities}, indent=2), 0o644)  # 저장소 컨테이너의 일반 사용자가 읽는다
    write(env_file, "".join(f"{k}={v}\n" for k, v in env.items()), 0o600)
    print("만들었습니다: .env, .local/s3.json (저장소에 올라가지 않습니다)")


def password():
    return "A" + secrets.token_hex(16)


def identity(name, actions, env):
    """저장소의 접근 키 하나. 값은 env에도 적는다"""
    access, secret = secrets.token_hex(10), secrets.token_hex(20)
    env[f"S3_{name}_ACCESS_KEY"], env[f"S3_{name}_SECRET_KEY"] = access, secret
    return {"name": name.lower(), "credentials": [{"accessKey": access, "secretKey": secret}], "actions": actions}


def add_missing(env_file, s3_file):
    """나중에 생긴 계정의 비밀번호와 접근 키를 더한다. 이 비밀번호들은 준비 명령이 DB에 다시 맞춘다"""
    text = env_file.read_text(encoding="utf-8")
    names = {line.split("=", 1)[0] for line in text.splitlines()}
    missing = [f"{name}_PASSWORD" for name in PASSWORDS if f"{name}_PASSWORD" not in names]
    if any("ADMIN" in name for name in missing):
        sys.exit(".env에 관리자 비밀번호가 없습니다. 데이터 볼륨과 함께 지우고 새로 만드세요.")
    added, s3 = {name: password() for name in missing}, json.loads(s3_file.read_text(encoding="utf-8"))
    keys = [n for n in IDENTITIES if f"S3_{n}_ACCESS_KEY" not in names]
    if keys:
        s3["identities"] = [i for i in s3["identities"] if i["name"].upper() not in keys] + [identity(n, IDENTITIES[n], added) for n in keys]
        # 컨테이너에 연결된 파일이라 새 파일로 바꾸지 않고 내용만 고친다. .env보다 먼저 써야 도중에 멈춰도 다시 실행하면 이어진다
        s3_file.write_text(json.dumps(s3, indent=2), encoding="utf-8")
    if added:
        with open(env_file, "a", encoding="utf-8") as f:
            if text and not text.endswith("\n"):
                f.write("\n")                  # 마지막 줄의 비밀번호에 이어 붙지 않게 한다
            f.write("".join(f"{name}={value}\n" for name, value in added.items()))
    print(f"더했습니다: {', '.join(added)}" if added else "이미 모두 있어 바꾸지 않았습니다.")
    if keys:
        print("새 접근 키를 쓰려면 저장소를 다시 시작하세요: docker compose restart storage")


def write(path, text, mode):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        os.chmod(path, mode)                                # PC의 umask 설정과 관계없이 같은 권한으로
        f.write(text)


if __name__ == "__main__":
    main()
