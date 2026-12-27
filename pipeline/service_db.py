"""서비스 DB: 역할, 구조, 대학. 준비: uv run python -m pipeline.service_db
구조가 바뀌었으면 --reset을 붙인다. 게시한 데이터를 모두 지우고 새로 만든다. 체험 로그인에 쓸 계정은 --demo로 만든다. 공개 데모의 DB는 --neon을 붙인다"""
import argparse
import hashlib
import re
import tomllib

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


def definitions(sections):
    """지표 정의서의 절. [(장과 절의 이름, 본문)]. 절이 없거나 이름이 겹치면 오류"""
    text = (settings.ROOT / "docs" / "02_metric-definitions.md").read_text(encoding="utf-8")
    chapter, found = "", []
    for mark, name, body in re.findall(r"^(##|###) (.+)\n((?:(?!##).*\n?)*)", text, re.M):
        if mark == "##":
            chapter, _, name = name.partition(". ")
        found.append((name, f"{chapter}장 {name}", re.sub(r"\]\([^)]*\)", "]", body).strip()))
    names = [name for name, _, _ in found]
    if wrong := [s for s in sections if names.count(s) != 1]:
        raise ValueError(f"지표 정의서에서 한 번만 나오는 절이 아닙니다: {', '.join(wrong)}")
    return [found[names.index(s)][1:] for s in sections]


def regulations(univs):
    """[(SQL, 값들)]. AI가 찾는 규정과 지표 정의. 파일이 원본이므로 실행할 때마다 모두 바꾼다"""
    found, ids = tomllib.loads((FOLDER / "regulations.toml").read_text(encoding="utf-8")), {u.code: u.id for u in univs}
    rows = [(None, "지표 정의서", location, d["keywords"], body) for d, (location, body) in zip(found["definition"], definitions([d["section"] for d in found["definition"]]))]
    rows += [(ids[r["university"]], r["title"], r["location"], r["keywords"], r["body"]) for r in found["regulation"] if r["university"] in ids]
    return [("delete from svc.regulation_doc", ()), *[("insert into svc.regulation_doc values (%s, %s, %s, %s, %s)", row) for row in rows]]


def accounts(univs):
    """체험 로그인의 계정 (web/src/lib/demo.ts). 비밀번호는 없고, 웹에서 체험 로그인을 켰을 때만 쓸 수 있다"""
    issuers = [(f"demo:{u.code}", u.id, DEMO_ROLES) for u in univs] + [("demo:PLATFORM", None, ("PLATFORM_ADMIN", "DATA_OPERATOR"))]
    return [("insert into svc.sso_config (issuer, university_id, client_id) values (%s, %s, 'demo') on conflict (issuer) do nothing", (issuer, univ)) for issuer, univ, _ in issuers] + [
        ("insert into svc.user_account (university_id, issuer, subject, role, display_name) values (%s, %s, %s, %s, '체험 계정') on conflict (issuer, subject) do nothing", (univ, issuer, role, role))
        for issuer, univ, roles in issuers for role in roles]


# 담당 학생이 가장 많은 교수와, 그 교수의 학생 가운데 볼 내역이 가장 많은 학생
PICK = """
    with now as (select a.slot, a.university_id, a.professor_key, a.student_key from svc.advisor_assignment a join svc.published_state p on p.active_slot = a.slot where a.university_id = %s and a.ended_on is null),
    chosen as (select professor_key from now group by 1 order by count(*) desc, 1 limit 1)
    select professor_key, student_key from now join chosen using (professor_key)
    order by (select count(*) from svc.lms_enrollment l where (l.slot, l.university_id, l.student_key) = (now.slot, now.university_id, now.student_key))
        + (select count(*) from svc.internship i where (i.slot, i.university_id, i.student_key) = (now.slot, now.university_id, now.student_key)) desc, student_key limit 1"""


def person_accounts(univ, issuer, professor, student):
    """(SQL, 값들). 교수와 학생의 계정을 게시된 사람과 연결한다. 게시한 학생이나 등록한 발급자가 없으면 0행이다. professor, student: (식별값, 이름)"""
    return f"""insert into svc.user_account (university_id, issuer, subject, role, person_key, display_name)
        select c.university_id, c.issuer, a.subject, a.role, a.person, a.name from ({PICK}) p
        cross join lateral (values (%s, 'PROFESSOR', p.professor_key, %s), (%s, 'STUDENT', p.student_key, %s)) a(subject, role, person, name)
        join svc.sso_config c on c.issuer = %s
        on conflict (issuer, subject) do update set person_key = excluded.person_key""", (univ, *professor, *student, issuer)


def demo_people(univs):
    """체험 로그인의 교수와 학생. 게시한 데이터에서 고르므로 게시한 뒤에 만든다"""
    return [person_accounts(u.id, f"demo:{u.code}", ("PROFESSOR", "체험 계정"), ("STUDENT", "체험 계정")) for u in univs]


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
        for query, params in universities(univs) + regulations(univs):
            con.execute(query, params)


def demo_accounts(admin, name, univs):
    """여러 번 실행해도 된다. 교수와 학생까지 만들었으면 True"""
    with psycopg.connect(**{**admin, "dbname": name}, options="-c role=migrator") as con:
        for query, params in accounts(univs):
            con.execute(query, params)
        return all([con.execute(query, params).rowcount for query, params in demo_people(univs)])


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
    if args.demo and not demo_accounts(admin, NAME, univs):
        print("게시한 학생이 없어 교수와 학생의 체험 계정은 만들지 못했습니다. 게시한 뒤 --demo로 다시 실행하세요")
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
