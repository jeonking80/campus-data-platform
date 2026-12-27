"""가상의 기존 취업관리 시스템(career 폴더, Laravel)의 DB를 만들고 데이터를 넣는다. 실행: uv run python -m generator.career --set CLEAN"""
import argparse
import csv
import os
import subprocess
import tempfile
from datetime import date, datetime
from pathlib import Path

from psycopg import sql

from pipeline import settings
from .load import lms_admin
from .reference import UNIVERSITIES

FOLDER = settings.ROOT / "career"


def artisan(*args, answer=None, **env):
    """answer: 비밀번호나 토큰을 묻는 명령에 줄 값. 명령줄에 적으면 다른 프로세스가 볼 수 있어 표준 입력으로 준다"""
    subprocess.run(["php", "artisan", *map(str, args)], cwd=FOLDER, check=True, input=answer and answer + "\n", text=True, env={**os.environ, **env})


def create_databases(env, *names):
    """LMS와 같은 PostgreSQL 서버에 이 시스템의 계정과 DB를 만든다"""
    with lms_admin(env) as con:
        con.autocommit = True                               # DB는 트랜잭션 안에서 만들 수 없다
        exists = con.execute("select 1 from pg_roles where rolname = 'career'").fetchone()
        con.execute(sql.SQL("{} role career login password {}").format(sql.SQL("alter" if exists else "create"), sql.Literal(env["CAREER_PASSWORD"])))
        for name in names:
            if not con.execute("select 1 from pg_database where datname = %s", (name,)).fetchone():
                con.execute(sql.SQL("create database {} owner career").format(sql.Identifier(name)))


def one_per_year(path, encoding):
    """생성기가 일부러 넣은 중복을 뺀 행. 고친 시스템처럼 학생과 조사연도마다 가장 늦게 고친 것을, 같으면 번호가 작은 것을 남긴다"""
    with open(path, encoding=encoding, newline="") as f:
        head, *rows = csv.reader(f)
    number, student, year, updated = (head.index(c) for c in ("record_id", "student_no", "survey_year", "updated_at"))
    kept = {}
    for r in sorted(rows, key=lambda r: (datetime.fromisoformat(r[updated]), -int(r[number]))):
        kept[r[student], r[year]] = r
    return [head, *sorted(kept.values(), key=lambda r: int(r[number]))]


def fill(env, folder, day=None, **database):
    """표를 만들고 두 대학의 취업 정보와 API 토큰을 넣는다"""
    artisan("migrate", "--force", **database)
    for univ, u in UNIVERSITIES.items():
        rows = one_per_year(folder / univ / "employment" / (day.isoformat() if day else "") / "employment.csv", u.encoding)
        with tempfile.NamedTemporaryFile("w", encoding=u.encoding, newline="", suffix=".csv") as f:
            csv.writer(f, lineterminator="\n").writerows(rows)
            f.flush()
            artisan("career:load", univ, f.name, **database)
        artisan("career:token", univ, answer=env[f"CAREER_API_{univ}_PASSWORD"], **database)


def main():
    parser = argparse.ArgumentParser(prog="python -m generator.career", description="취업관리 시스템의 DB를 만들고 취업 정보를 채운다. 있던 취업 정보는 지워진다.")
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--set", default="CLEAN", choices=("CLEAN", "S1", "DAYS"))
    parser.add_argument("--day", type=date.fromisoformat, help="DAYS 세트의 기준일. 예: 2026-12-19")
    args = parser.parse_args()
    if (args.set == "DAYS") != bool(args.day):
        parser.error("--day는 DAYS 세트에서만 쓰며, DAYS 세트에는 반드시 필요합니다")
    env = settings.load_env()
    create_databases(env, "career", "career_test")          # career_test는 시험이 표를 지우고 다시 만드는 DB다
    fill(env, args.data / args.set, args.day)


if __name__ == "__main__":
    main()
