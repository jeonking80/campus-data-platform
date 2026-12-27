"""실제 LLM에 평가 질문 30개를 3회씩 묻는다 (AI-01). 준비: 서비스 DB 게시, web/.env.local의 LLM_API_KEY
로컬 서비스 DB를 시험용으로 복사해 쓰고 끝나면 지운다. 결과는 docs/results/phase-7-answers.json에 남긴다"""
import os
import secrets
import subprocess
import sys
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from pipeline import service_db, settings  # noqa: E402


def main():
    env = settings.load_env()
    local = dict(line.split("=", 1) for line in (ROOT / "web" / ".env.local").read_text(encoding="utf-8").splitlines() if "=" in line)
    llm = {k: os.environ.get(k) or local.get(k, "") for k in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL", "LLM_TIMEOUT_MS")}
    if not llm["LLM_API_KEY"]:
        print("web/.env.local에 LLM_API_KEY를 넣으세요")
        return 2
    admin = settings.postgres(env, "SERVICE_PORT", 5434, dbname="postgres", user="postgres", password=env["SERVICE_ADMIN_PASSWORD"])
    name, password = f"eval_{secrets.token_hex(4)}", secrets.token_hex(16)
    url = "postgresql://{user}:{password}@{host}:{port}/{dbname}".format
    with psycopg.connect(**admin, autocommit=True) as con:
        con.execute(f"create database {name} template {service_db.NAME} strategy file_copy")
        con.execute(f"create role {name} login password '{password}' in role app_user")
    try:
        return subprocess.run(["npx", "playwright", "test", "-c", "eval.config.ts"], cwd=ROOT / "web", env={
            **os.environ, **llm, "NODE_USE_ENV_PROXY": "1", "DEMO_LOGIN": "1", "DATABASE_URL": url(**{**admin, "user": name, "password": password, "dbname": name}), "TEST_ADMIN_URL": url(**{**admin, "dbname": name}),
            "EVAL_OUTPUT": os.environ.get("EVAL_OUTPUT") or str(ROOT / "docs" / "results" / "phase-7-answers.json")}).returncode
    finally:
        with psycopg.connect(**admin, autocommit=True) as con:
            con.execute(f"drop database {name} with (force)")
            con.execute(f"drop role {name}")


if __name__ == "__main__":
    raise SystemExit(main())
