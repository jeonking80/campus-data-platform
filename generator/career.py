"""가상의 기존 취업관리 시스템(career 폴더, Laravel)의 DB를 만들고 데이터를 넣는다. 실행: uv run python -m generator.career --set CLEAN"""
import argparse
import subprocess
from pathlib import Path

from psycopg import sql

from pipeline import settings
from .load import lms_admin
from .reference import UNIVERSITIES

FOLDER = settings.ROOT / "career"


def artisan(*args):
    subprocess.run(["php", "artisan", *args], cwd=FOLDER, check=True)


def create_databases(env):
    """LMS와 같은 PostgreSQL 서버에 이 시스템의 계정과 DB를 만든다. career_test는 시험이 표를 지우고 다시 만드는 DB다"""
    with lms_admin(env) as con:
        con.autocommit = True                               # DB는 트랜잭션 안에서 만들 수 없다
        exists = con.execute("select 1 from pg_roles where rolname = 'career'").fetchone()
        con.execute(sql.SQL("{} role career login password {}").format(sql.SQL("alter" if exists else "create"), sql.Literal(env["CAREER_PASSWORD"])))
        for name in ("career", "career_test"):
            if not con.execute("select 1 from pg_database where datname = %s", (name,)).fetchone():
                con.execute(sql.SQL("create database {} owner career").format(sql.Identifier(name)))


def main():
    parser = argparse.ArgumentParser(prog="python -m generator.career", description="취업관리 시스템의 DB를 만들고 취업 정보를 채운다. 있던 취업 정보는 지워진다.")
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--set", default="CLEAN", choices=("CLEAN", "S1"))
    args = parser.parse_args()
    create_databases(settings.load_env())
    artisan("migrate", "--force")
    for univ in UNIVERSITIES:
        artisan("career:load", univ, str((args.data / args.set / univ / "employment" / "employment.csv").resolve()))


if __name__ == "__main__":
    main()
