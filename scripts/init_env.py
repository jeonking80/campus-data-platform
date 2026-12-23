#!/usr/bin/env python3
"""로컬 실행에 쓸 비밀번호와 S3 접근 키를 새로 만든다. 이미 있으면 바꾸지 않는다. 실행: python3 scripts/init_env.py"""
import json
import os
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUCKETS = ("lake-raw", "lake-quarantine", "lake-refined", "lake-pii")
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
    if env_file.exists() or s3_file.exists():
        sys.exit("이미 .env 또는 .local/s3.json이 있어 바꾸지 않았습니다. 새로 만들려면 데이터 볼륨과 함께 지우세요.")
    env = {f"{name}_ADMIN_PASSWORD": "A" + secrets.token_hex(16) for name in ("ORACLE", "LMS", "SERVICE")}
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


def write(path, text, mode):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        os.chmod(path, mode)                                # PC의 umask 설정과 관계없이 같은 권한으로
        f.write(text)


if __name__ == "__main__":
    main()
