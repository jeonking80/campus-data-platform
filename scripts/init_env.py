#!/usr/bin/env python3
"""로컬 실행에 쓸 비밀번호와 S3 접근 키를 만든다. 이미 있는 값은 바꾸지 않고 빠진 것만 더한다. 실행: python3 scripts/init_env.py"""
import json
import os
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUCKETS = ("lake-raw", "lake-quarantine", "lake-refined", "lake-pii")
PASSWORDS = ("ORACLE_ADMIN", "LMS_ADMIN", "SERVICE_ADMIN", "ORACLE_READER", "LMS_READER", "OPS")
# 작업마다 필요한 버킷만 허용한다 (데이터 설계서 5장)
IDENTITIES = {
    "COLLECTOR": ["Read:lake-raw", "List:lake-raw", "Write:lake-raw"],
    "REFINER": ["Read:lake-raw", "List:lake-raw"]
    + [f"{action}:{b}" for b in BUCKETS[1:] for action in ("Read", "List", "Write")],
    "AGGREGATOR": ["Read:lake-refined", "List:lake-refined"],
    "ADMIN": ["Admin"],
}


def main():
    env_file, s3_file = ROOT / ".env", ROOT / ".local" / "s3.json"
    if env_file.exists() != s3_file.exists():
        sys.exit(".env와 .local/s3.json 중 하나만 있어 바꾸지 않았습니다. 새로 만들려면 데이터 볼륨과 함께 지우세요.")
    if env_file.exists():
        add_missing(env_file)
        return
    env = {f"{name}_PASSWORD": password() for name in PASSWORDS}
    env["STUDENT_KEY_SECRET"] = secrets.token_hex(32)      # 가명 키용. 바꾸면 모든 student_key가 바뀐다
    identities = []
    for name, actions in IDENTITIES.items():
        access, secret = secrets.token_hex(10), secrets.token_hex(20)
        env[f"S3_{name}_ACCESS_KEY"], env[f"S3_{name}_SECRET_KEY"] = access, secret
        identities.append({"name": name.lower(), "credentials": [{"accessKey": access, "secretKey": secret}], "actions": actions})
    s3_file.parent.mkdir(mode=0o700, exist_ok=True)
    s3_file.parent.chmod(0o700)
    write(s3_file, json.dumps({"identities": identities}, indent=2), 0o644)  # 저장소 컨테이너의 일반 사용자가 읽는다
    write(env_file, "".join(f"{k}={v}\n" for k, v in env.items()), 0o600)
    print("만들었습니다: .env, .local/s3.json (저장소에 올라가지 않습니다)")


def password():
    return "A" + secrets.token_hex(16)


def add_missing(env_file):
    """나중에 생긴 계정의 비밀번호를 더한다. 이 비밀번호들은 준비 명령이 DB에 다시 맞춘다"""
    text = env_file.read_text(encoding="utf-8")
    names = {line.split("=", 1)[0] for line in text.splitlines()}
    missing = [f"{name}_PASSWORD" for name in PASSWORDS if f"{name}_PASSWORD" not in names]
    if any("ADMIN" in name for name in missing):
        sys.exit(".env에 관리자 비밀번호가 없습니다. 데이터 볼륨과 함께 지우고 새로 만드세요.")
    if missing:
        with open(env_file, "a", encoding="utf-8") as f:
            if text and not text.endswith("\n"):
                f.write("\n")                  # 마지막 줄의 비밀번호에 이어 붙지 않게 한다
            f.write("".join(f"{name}={password()}\n" for name in missing))
    print(f"더했습니다: {', '.join(missing)}" if missing else "이미 모두 있어 바꾸지 않았습니다.")


def write(path, text, mode):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        os.chmod(path, mode)                                # PC의 umask 설정과 관계없이 같은 권한으로
        f.write(text)


if __name__ == "__main__":
    main()
