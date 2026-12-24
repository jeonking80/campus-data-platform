"""서비스 DB: 역할, 구조, 대학. 준비: uv run python -m pipeline.service_db
구조가 바뀌었으면 --reset을 붙인다. 게시한 데이터를 모두 지우고 새로 만든다"""
import argparse
import hashlib

import psycopg
from psycopg import sql

from . import settings

NAME, FOLDER = "svc", settings.ROOT / "service_db"


class SchemaChanged(RuntimeError):
    """DB의 구조가 지금의 schema.sql로 만든 것이 아님"""


def publisher(env):
    return settings.postgres(env, "SERVICE_PORT", 5434, dbname=NAME, user="publisher", password=env["PUBLISHER_PASSWORD"])


def prepare(admin, name, passwords, univs, reset=False):
    """로컬의 데이터베이스를 준비한다. 여러 번 실행해도 된다. admin: 관리자의 접속 정보. passwords: {역할: 비밀번호}"""
    ident, schema = sql.Identifier(name), (FOLDER / "schema.sql").read_text(encoding="utf-8")
    digest = hashlib.sha256(schema.encode()).hexdigest()
    with psycopg.connect(**admin, autocommit=True) as con:
        con.execute("select pg_advisory_lock(20263)")           # 두 곳에서 함께 역할을 바꾸면 한쪽이 오류로 끝난다
        con.execute((FOLDER / "roles.sql").read_text(encoding="utf-8"))
        # 테이블의 소유자. Neon의 기본 소유자와 같은 조건이고, 로컬에서는 관리자만 이 역할로 바꿀 수 있다
        if not con.execute("select 1 from pg_roles where rolname = 'migrator'").fetchone():
            con.execute("create role migrator nologin nosuperuser bypassrls")
        for role, password in passwords.items():
            con.execute(sql.SQL("alter role {} password {}").format(sql.Identifier(role), sql.Literal(password)))
        if not con.execute("select 1 from pg_database where datname = %s", (name,)).fetchone():
            con.execute(sql.SQL("create database {}").format(ident))
        con.execute(sql.SQL("alter database {} owner to migrator").format(ident))
        con.execute(sql.SQL("revoke connect on database {} from public").format(ident))
        con.execute(sql.SQL("grant connect on database {} to publisher, app_user").format(ident))
    with psycopg.connect(**{**admin, "dbname": name}, options="-c role=migrator") as con:
        found = con.execute("select obj_description(oid, 'pg_namespace') from pg_namespace where nspname = 'svc'").fetchone()
        if found and reset:
            con.execute("drop schema svc cascade")
        elif found and found[0] != digest:
            raise SchemaChanged("서비스 DB의 구조가 schema.sql과 다릅니다. 게시한 데이터를 지우고 새로 만들려면 --reset을 붙이세요")
        if not found or reset:
            con.execute(schema)
            con.execute(sql.SQL("comment on schema svc is {}").format(sql.Literal(digest)))
        con.cursor().executemany("""insert into svc.university values (%s, %s, %s, %s)
                                    on conflict (university_id) do update set code = excluded.code, name = excluded.name, sido_code = excluded.sido_code""",
                                 [(u.id, u.code, u.name, u.sido) for u in univs])


def main():
    parser = argparse.ArgumentParser(prog="python -m pipeline.service_db")
    parser.add_argument("--reset", action="store_true", help="게시한 데이터를 모두 지우고 구조를 새로 만든다")
    reset, env = parser.parse_args().reset, settings.load_env()
    admin = settings.postgres(env, "SERVICE_PORT", 5434, dbname="postgres", user="postgres", password=env["SERVICE_ADMIN_PASSWORD"])
    try:
        prepare(admin, NAME, {"publisher": env["PUBLISHER_PASSWORD"], "app_user": env["APP_USER_PASSWORD"]}, settings.universities().values(), reset)
    except SchemaChanged as e:
        print(e)
        return 1
    print("서비스 DB를 준비했습니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
