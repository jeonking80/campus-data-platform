"""서비스 DB: 역할, 구조, 대학. 준비: uv run python -m pipeline.service_db
구조가 바뀌었으면 --reset을 붙인다. 게시한 데이터를 모두 지우고 새로 만든다. 체험 로그인에 쓸 계정은 --demo로 만든다. 공개 데모의 DB는 --neon을 붙인다"""
import argparse
import hashlib

import psycopg
from psycopg import sql

from . import settings

NAME, FOLDER = "svc", settings.ROOT / "service_db"
DEMO_ROLES = ("UNIV_ADMIN", "CAREER_STAFF", "PROJECT_STAFF")


class SchemaChanged(RuntimeError):
    """DB의 구조가 지금의 schema.sql로 만든 것이 아님"""


def publisher(env):
    return settings.postgres(env, "SERVICE_PORT", 5434, dbname=NAME, user="publisher", password=env["PUBLISHER_PASSWORD"])


def structure():
    """(schema.sql, 그 지문). 지문은 만들 때 DB에 적어 두고, 구조가 바뀌었는지 볼 때 비교한다"""
    schema = (FOLDER / "schema.sql").read_text(encoding="utf-8")
    return schema, hashlib.sha256(schema.encode()).hexdigest()


def universities(univs):
    """[(SQL, 값들)]. 처음 한 번만 넣는다. 그 뒤로는 시스템 관리 화면에서 바꾼 것을 덮어쓰지 않는다"""
    return [("""insert into svc.university values (%s, %s, %s, %s)
                on conflict (university_id) do nothing""", (u.id, u.code, u.name, u.sido)) for u in univs]


def accounts(univs):
    """체험 로그인의 계정 (web/src/lib/demo.ts). 비밀번호는 없고, 웹에서 체험 로그인을 켰을 때만 쓸 수 있다"""
    issuers = [(f"demo:{u.code}", u.id, DEMO_ROLES) for u in univs] + [("demo:PLATFORM", None, ("PLATFORM_ADMIN", "DATA_OPERATOR"))]
    return [("insert into svc.sso_config (issuer, university_id, client_id) values (%s, %s, 'demo') on conflict (issuer) do nothing", (issuer, univ)) for issuer, univ, _ in issuers] + [
        ("insert into svc.user_account (university_id, issuer, subject, role, display_name) values (%s, %s, %s, %s, '체험 계정') on conflict (issuer, subject) do nothing", (univ, issuer, role, role))
        for issuer, univ, roles in issuers for role in roles]


def prepare(admin, name, passwords, univs, reset=False):
    """로컬의 데이터베이스를 준비한다. 여러 번 실행해도 된다. admin: 관리자의 접속 정보. passwords: {역할: 비밀번호}"""
    ident, (schema, digest) = sql.Identifier(name), structure()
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
        for query, params in universities(univs):
            con.execute(query, params)


def demo_accounts(admin, name, univs):
    """여러 번 실행해도 된다"""
    with psycopg.connect(**{**admin, "dbname": name}, options="-c role=migrator") as con:
        for query, params in accounts(univs):
            con.execute(query, params)


def main():
    parser = argparse.ArgumentParser(prog="python -m pipeline.service_db")
    parser.add_argument("--reset", action="store_true", help="게시한 데이터를 모두 지우고 구조를 새로 만든다")
    parser.add_argument("--demo", action="store_true", help="체험 로그인에 쓸 계정을 만든다")
    parser.add_argument("--neon", action="store_true", help="로컬이 아니라 공개 데모의 Neon을 준비한다")
    args, env, univs = parser.parse_args(), settings.load_env(), settings.universities().values()
    if args.neon:
        return neon_main(args, env, univs)
    admin = settings.postgres(env, "SERVICE_PORT", 5434, dbname="postgres", user="postgres", password=env["SERVICE_ADMIN_PASSWORD"])
    try:
        prepare(admin, NAME, {"publisher": env["PUBLISHER_PASSWORD"], "app_user": env["APP_USER_PASSWORD"]}, univs, args.reset)
    except SchemaChanged as e:
        print(e)
        return 1
    if args.demo:
        demo_accounts(admin, NAME, univs)
    print("서비스 DB를 준비했습니다.")
    return 0


def neon_main(args, env, univs):
    from . import neon          # neon이 이 파일을 쓴다
    if not env.get("NEON_DATABASE_URL"):
        print(".env에 NEON_DATABASE_URL이 없습니다. README의 '공개 데모에 올리기'를 확인하세요")
        return 2
    if not env.get("NEON_APP_USER_PASSWORD"):
        print(".env에 NEON_APP_USER_PASSWORD가 없습니다. python3 scripts/init_env.py를 실행하면 더해집니다")
        return 2
    try:
        neon.prepare(neon.Neon(env["NEON_DATABASE_URL"]), env["NEON_APP_USER_PASSWORD"], univs, args.reset, args.demo)
    except (SchemaChanged, neon.UploadRefused, neon.NeonError) as e:
        print(e)
        return 1
    print("Neon을 준비했습니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
