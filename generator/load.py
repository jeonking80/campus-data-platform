"""생성한 데이터를 로컬 원천(Oracle, LMS DB, 파일 폴더)에 넣는다. 실행: uv run python -m generator.load --set CLEAN

원천 시스템 역할이므로 관리자 계정을 쓴다. 수집기는 여기서 만든 읽기 전용 계정만 쓴다."""
import argparse
import csv
import json
import shutil
import time
from datetime import date, datetime
from pathlib import Path

import oracledb
import psycopg
from psycopg import sql

from pipeline import settings
from .reference import UNIVERSITIES
from .timeline import collected_at

INBOX = settings.ROOT / ".local" / "inbox"
ORACLE = {      # 학과 코드와 학적 상태는 오래된 학사 시스템처럼 길이가 고정된 CHAR로 둔다
    "DEPT": "DEPT_CD char(6) primary key, DEPT_NM varchar2(60 char), COLLEGE_NM varchar2(60 char), ENTR_QUOTA number(5)",
    "PROFESSOR": "PROF_NO varchar2(10) primary key, DEPT_CD char(6), EMP_YN char(1)",
    "STUDENT": """STDNT_NO varchar2(12) primary key, STDNT_NM varchar2(60 char), DEPT_CD char(6), STATUS_CD char(5), GRADE_YR number(1),
                  ENTR_YR number(4), GRAD_DT date, FRGN_YN char(1), TEL_NO varchar2(20), EMAIL varchar2(100), UPD_DT date not null""",
    "ADVISOR": "STDNT_NO varchar2(12), PROF_NO varchar2(10), START_DT date, END_DT date, primary key (STDNT_NO, PROF_NO, START_DT)",
    "COURSE": "COURSE_CD varchar2(10) primary key, COURSE_NM varchar2(60 char), CREDIT number(2)",
    "GRADE": """GRADE_ID number(10) primary key, STDNT_NO varchar2(12), COURSE_CD varchar2(10), YR number(4), TERM char(1), SCORE number(5,2),
                GRD varchar2(2), UPD_DT date not null""",
}
LMS = {
    "LMS_COURSE": ("course", "course_id int primary key, course_name text"),
    "PROGRAM": ("program", "program_id int primary key, program_name text, year int"),
    "LMS_ENROLLMENT": ("enrollment", """enrollment_id bigint primary key, student_no text, course_id int, enrolled_on date, status text,
                       progress_pct int, completed_at timestamptz, updated_at timestamptz not null"""),
    "PROGRAM_PARTICIPATION": ("program_participation", """participation_id bigint primary key, student_no text, program_id int, status text,
                              updated_at timestamptz not null"""),
}
KEY = {"GRADE": ["GRADE_ID"], "STUDENT": ["STDNT_NO"], "ADVISOR": ["STDNT_NO", "PROF_NO", "START_DT"], "LMS_ENROLLMENT": ["enrollment_id"],
       "PROGRAM_PARTICIPATION": ["participation_id"]}


def rows_of(path):
    with open(path, encoding="utf-8", newline="") as f:
        head, *rows = csv.reader(f)
    return head, [[v or None for v in r] for r in rows]


# ── 접속 ─────────────────────────────────────────────

def oracle_admin(env):
    con = oracledb.connect(user="system", password=env["ORACLE_ADMIN_PASSWORD"], dsn=settings.oracle_dsn(env))
    # 생성된 날짜는 '2026-12-23'이나 '2026-12-23 10:00:00'이다
    con.cursor().execute("alter session set nls_date_format = 'YYYY-MM-DD HH24:MI:SS'")
    return con


def lms_admin(env):
    return psycopg.connect(**settings.postgres(env, "LMS_PORT", 5433, dbname="lms", user="postgres", password=env["LMS_ADMIN_PASSWORD"]),
                           options="-c timezone=Asia/Seoul")


def reader(univ):
    return f"{univ}_READER"


def haksa_login(env, univ):
    return {"user": reader(univ), "password": env["ORACLE_READER_PASSWORD"], "dsn": settings.oracle_dsn(env)}


def lms_login(env, univ):
    return settings.postgres(env, "LMS_PORT", 5433, dbname="lms", user=reader(univ).lower(), password=env["LMS_READER_PASSWORD"])


# ── 처음부터 다시 넣기 ──────────────────────────────────

def load_oracle(con, univ, folder, password):
    schema, account = f"{univ}_HAKSA", reader(univ)
    cur = con.cursor()

    def exists(view, column, name, extra=""):
        return cur.execute(f"select 1 from {view} where {column} = :1{extra}", [name]).fetchone()

    if not exists("dba_users", "username", schema):
        cur.execute(f"create user {schema} no authentication quota unlimited on users default tablespace users")
    # 식별자는 이 파일의 상수이고, 비밀번호는 init_env.py가 만든 영문과 숫자다
    cur.execute(f'{"alter" if exists("dba_users", "username", account) else "create"} user {account} identified by "{password}"')
    cur.execute(f"grant create session to {account}")
    for name, columns in ORACLE.items():
        cur.execute(f"drop table if exists {schema}.{name} purge")
        cur.execute(f"create table {schema}.{name} ({columns})")
        head, rows = rows_of(folder / f"{name}.csv")
        cur.executemany(f"insert into {schema}.{name} ({', '.join(head)}) values ({', '.join(f':{i}' for i in range(1, len(head) + 1))})", rows)
        cur.execute(f"grant read on {schema}.{name} to {account}")      # SELECT 권한은 행을 잠글 수도 있어 READ를 준다
    con.commit()
    # 방금 만든 표는 읽기 전용 트랜잭션에서 잠시 읽을 수 없다(ORA-01466). 읽을 수 있을 때까지 기다린다
    for _ in range(50):
        try:
            cur.execute("set transaction read only")
            for name in ORACLE:
                cur.execute(f"select count(*) from {schema}.{name}")
            return
        except oracledb.DatabaseError as e:
            if e.args[0].full_code != "ORA-01466":
                raise
            time.sleep(0.2)
        finally:
            con.rollback()
    raise TimeoutError("새로 만든 학사 표를 읽을 수 없습니다")


def load_lms(con, univ, folder, password):
    schema, account = sql.Identifier(univ.lower()), sql.Identifier(reader(univ).lower())
    exists = con.execute("select 1 from pg_roles where rolname = %s", (reader(univ).lower(),)).fetchone()
    con.execute(sql.SQL("{} role {} login password {}").format(sql.SQL("alter" if exists else "create"), account, sql.Literal(password)))
    con.execute(sql.SQL("create schema if not exists {}").format(schema))
    for name, (table, columns) in LMS.items():
        target = sql.SQL("{}.{}").format(schema, sql.Identifier(table))
        con.execute(sql.SQL("drop table if exists {}").format(target))
        con.execute(sql.SQL("create table {} ({})").format(target, sql.SQL(columns)))
        head, rows = rows_of(folder / f"{name}.csv")
        with con.cursor().copy(sql.SQL("copy {} ({}) from stdin").format(target, sql.SQL(", ").join(map(sql.Identifier, head)))) as copy:
            for r in rows:
                copy.write_row(r)
    con.execute(sql.SQL("grant usage on schema {} to {}").format(schema, account))
    con.execute(sql.SQL("grant select on all tables in schema {} to {}").format(schema, account))
    con.commit()


def deliver(univ, employment, industry, inbox=INBOX):
    """원천 시스템이 파일을 보낸 것처럼 수집 폴더에 놓는다"""
    for source, name in ((employment, "employment"), (industry, "industry")):
        target = inbox / univ / name
        target.mkdir(parents=True, exist_ok=True)
        for file in source.iterdir():
            shutil.copyfile(file, target / file.name)


# ── 7일치 변경 이력 ────────────────────────────────────

def events_between(folder, after, until):
    """after보다 뒤이고 until까지 원천에 보이게 된 변경"""
    for line in (folder / "events.jsonl").read_text(encoding="utf-8").splitlines():
        e = json.loads(line)
        if (after is None or datetime.fromisoformat(e["visible_at"]) > after) and datetime.fromisoformat(e["visible_at"]) <= until:
            yield e


def apply_events(oracle, lms, univ, events):
    for e in events:
        name = e["table"]
        if name == "EMPLOYMENT":
            continue                            # 취업 등록은 날짜별 파일로 받는다
        row = {**(e["row"] if e["op"] == "upsert" else e["key"])}
        if name in ORACLE:
            cur, target, mark = oracle.cursor(), f"{univ}_HAKSA.{name}", ":{}"
        else:
            cur, target, mark = lms.cursor(), f"{univ.lower()}.{LMS[name][0]}", "%s"
        where = " and ".join(f"{k} = {mark.format(i)}" for i, k in enumerate(KEY[name], 1))
        cur.execute(f"delete from {target} where {where}", [row[k] for k in KEY[name]])
        if e["op"] == "upsert":
            cur.execute(f"insert into {target} ({', '.join(row)}) values ({', '.join(mark.format(i) for i in range(1, len(row) + 1))})", list(row.values()))
    oracle.commit()
    lms.commit()


def load(folder, univ, env, day=None, inbox=INBOX, name=None):
    """day를 주면 DAYS 세트를 그 기준일의 다음 날 새벽 상태로 만든다. name은 원천에서 쓸 대학 이름이고 시험에서만 바꾼다"""
    base, name = folder / univ / "initial" if day else folder / univ, name or univ
    with oracle_admin(env) as oracle, lms_admin(env) as lms:
        load_oracle(oracle, name, base / "haksa", env["ORACLE_READER_PASSWORD"])
        load_lms(lms, name, base / "lms", env["LMS_READER_PASSWORD"])
        if day:
            apply_events(oracle, lms, name, events_between(folder / univ, None, collected_at(day)))
    deliver(name, folder / univ / "employment" / (day.isoformat() if day else ""), folder / univ / "industry", inbox)


def main():
    parser = argparse.ArgumentParser(prog="python -m generator.load", description="생성한 데이터를 로컬 원천에 넣는다. 원천에 있던 데이터는 지워진다.")
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--set", default="CLEAN", choices=("CLEAN", "S1", "ERR", "DAYS"))
    parser.add_argument("--day", type=date.fromisoformat, help="DAYS 세트의 기준일. 예: 2026-12-19")
    args = parser.parse_args()
    if (args.set == "DAYS") != bool(args.day):
        parser.error("--day는 DAYS 세트에서만 쓰며, DAYS 세트에는 반드시 필요합니다")
    env = settings.load_env()
    for univ in UNIVERSITIES:
        load(args.data / args.set, univ, env, args.day)
        print(f"넣었습니다: {args.set} {univ}")


if __name__ == "__main__":
    main()
