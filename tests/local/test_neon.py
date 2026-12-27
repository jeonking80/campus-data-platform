"""공개 데모의 Neon이 로컬과 같은지 본다 (NEO-01, 03, 04). 읽기만 한다. python -m pipeline upload를 실행한 뒤 확인한다.
NEON_DATABASE_URL이 이 PC의 주소면 Neon을 흉내 낸 서버로 접속한다."""
import os
from contextlib import nullcontext

import psycopg
import pytest

from fake_neon import serve
from harness import admin_login
from pipeline import settings
from pipeline.neon import DIGEST, SLOT_DIGEST, TABLES, Neon, NeonError
from pipeline.publish import DETAIL

ENV = settings.load_env()
URL = os.environ.get("NEON_DATABASE_URL") or ENV.get("NEON_DATABASE_URL")
pytestmark = [pytest.mark.local, pytest.mark.skipif(not URL, reason=".env에 NEON_DATABASE_URL이 없음")]


@pytest.fixture(scope="module")
def both():
    """같은 문장들을 두 DB에서 각각 한 트랜잭션으로 실행한다. 결과는 문장마다 [[글자]]. Neon에서는 오류가 없으면 커밋되므로 읽는 문장만 넣는다"""
    def local(*statements):
        with psycopg.connect(**{**admin_login(), "dbname": "svc"}) as con:
            found = [con.pgconn.exec_params(s.encode(), []) if i else con.execute("select 1").pgresult for i, s in enumerate(("", *statements))][1:]
            bad = next((r for r in found if r.error_message), None)
            if bad:
                raise NeonError(bad.error_field(psycopg.pq.DiagnosticField.SQLSTATE).decode())
            con.rollback()
            return [[[v if v is None else v.decode() for v in (r.get_value(i, j) for j in range(r.nfields))] for i in range(r.ntuples)] for r in found]
    with serve(URL) if "@127.0.0.1" in URL else nullcontext(Neon(URL)) as neon:
        yield local, lambda *statements: [[list(row.values()) for row in rows] for rows in neon.run(*statements)]


def context(role, university="", user="", person=""):
    return "set local time zone 'UTC'", f"set local role {role}", f"select set_config('app.role', '{user}', true), set_config('app.university_id', '{university}', true), set_config('app.person_key', '{person}', true)"


SAME = {
    "RLS": "select relname, relkind, relrowsecurity, relforcerowsecurity from pg_class where relnamespace = 'svc'::regnamespace and relkind in ('r', 'p', 'v')",
    "정책": "select tablename, policyname, roles, cmd, qual, with_check from pg_policies where schemaname = 'svc'",
    "표 권한": "select grantee, table_name, privilege_type from information_schema.role_table_grants where table_schema = 'svc' and grantee in ('app_user', 'publisher', 'PUBLIC')",
    "함수": "select p.proname, p.prosecdef, p.proconfig, has_function_privilege('app_user', p.oid, 'execute') as app, has_function_privilege('publisher', p.oid, 'execute') as pub from pg_proc p where pronamespace = 'svc'::regnamespace",
    "역할": "select rolname, rolsuper, rolbypassrls, rolcreaterole, rolcreatedb, rolreplication, rolconfig from pg_roles where rolname in ('app_user', 'publisher')",
    "제약": "select conrelid::regclass, conname, pg_get_constraintdef(oid) from pg_constraint where connamespace = 'svc'::regnamespace",
}


@pytest.mark.parametrize("name", SAME)
def test_neo01_structure(both, name):
    # 두 DB의 글자 정렬 규칙이 다를 수 있어 여기에서 정렬한다
    local, remote = (sorted(map(str, run(SAME[name])[0])) for run in both)
    assert remote == local and local


@pytest.mark.parametrize("university, user", (("1", "UNIV_ADMIN"), ("2", "UNIV_ADMIN"), ("1", "CAREER_STAFF"), ("2", "PROJECT_STAFF"), ("1", "PROFESSOR"), ("2", "STUDENT"), ("", "DATA_OPERATOR"), ("", "PLATFORM_ADMIN"), ("1", ""), ("", "")))
def test_neo01_every_role_sees_the_same(both, university, user):
    """역할과 대학마다 보이는 행이 로컬과 같다. 문맥이 없으면 0행이다. 교수와 학생은 체험 계정과 이어진 사람으로 본다"""
    found = []
    for run in both:
        (((slot,),), people) = run("select active_slot from svc.published_state", f"select person_key from svc.user_account where issuer in ('demo:GAON', 'demo:NURI') and university_id::text = '{university}' and role = '{user}' and person_key is not null")
        person = people[0][0] if user in ("PROFESSOR", "STUDENT") else ""
        queries = [f"select '{t}' as name, {DIGEST.format(t)} as digest" for t in (*TABLES, "regulation_doc")] + [f"select '{t}' as name, {SLOT_DIGEST.format(t, slot)} as digest" for t in DETAIL]
        found.append((person, run(*context("app_user", university, user, person), *queries)[3:]))
    local, remote = found
    assert remote == local
    seen = {name for ((name, digest),) in remote[1] if digest != "0:0"}
    assert ("student" in seen) == (user in ("CAREER_STAFF", "PROJECT_STAFF", "PROFESSOR", "STUDENT")) and (seen or not (university and user))


@pytest.mark.parametrize("role, query", (
    ("app_user", "insert into svc.release (release_id, university_id, as_of_date) values ('X', 1, '2026-01-01')"), ("app_user", "delete from svc.metric_value"),
    ("app_user", "select * from svc.student_a"), ("app_user", "select svc.reset_inactive_slot()"), ("publisher", "update svc.published_state set active_slot = 'b'"),
    ("publisher", "truncate svc.student"), ("publisher", "select * from svc.user_account"), ("app_user", "create table svc.mine (id int)")))
def test_neo01_denied(both, role, query):
    for run in both:
        with pytest.raises(NeonError, match="^42501"):
            run(*context(role, "1", "UNIV_ADMIN"), query, "select '거부되지 않았음'::int")      # 권한이 잘못돼 실행됐더라도 커밋되지 않게 한다


def test_neo03_neo04(both):
    """활성 슬롯의 학생 상세가 로컬과 모두 같고, 크기가 목표 안이다. 연락처는 있을 수 없는 번호와 주소뿐이다"""
    details = []
    for run in both:
        ((slot,),), = run("select active_slot from svc.published_state")
        details.append(run("set local time zone 'UTC'", *(f"select {SLOT_DIGEST.format(t, slot)}" for t in DETAIL))[1:])
    local, remote = details
    assert remote == local and [["0:0"]] not in remote
    _, remote = both
    assert remote("select count(*) from svc.student_pii where phone !~ '^000-' or email !~ '@example\\.invalid$'") == [[["0"]]]
    (((size,),),) = remote("select pg_database_size(current_database())")
    print(f"\nNeon의 크기: {int(size) / 2**20:.1f}MB")
    assert int(size) < 200 * 2**20
