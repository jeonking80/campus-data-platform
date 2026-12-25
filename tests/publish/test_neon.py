"""로컬의 게시 결과를 Neon에 올리기 (PUB-37~40). Neon을 흉내 낸 서버로 확인한다"""
import json
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import psycopg
import pytest
from psycopg.rows import dict_row

from fake_neon import serve
from pipeline import neon as uploader
from pipeline import service_db
from pipeline.neon import TABLES, NeonError, UploadRefused
from pipeline.publish import DETAIL, LOCK
from pipeline.sources import KST
from school import DAYS, UNIVS

ONE, TWO, THREE = DAYS[:3]
ALL = list(UNIVS.values())
BAD = {"row_no": 3, "column_name": "SCORE", "reason_code": "RANGE_INVALID", "is_derived": False}


@pytest.fixture(scope="module")
def database(databases):
    """새 Neon 프로젝트와 같은 조건의 빈 데이터베이스. 소유자는 슈퍼유저가 아니다"""
    admin, name = databases[0], f"test_{secrets.token_hex(4)}_neon"
    password = secrets.token_hex(8)
    with psycopg.connect(**admin, autocommit=True) as con:
        con.execute(f"create role {name} login createrole createdb bypassrls password '{password}'")
        # Neon에서는 소유자가 이 역할들을 직접 만들어 관리 권한이 있다
        con.execute(f"grant publisher, app_user to {name} with admin true, inherit false, set false")
    yield name, f"postgresql://{name}:{password}@{admin['host']}:{admin['port']}/{name}"
    with psycopg.connect(**admin, autocommit=True) as con:
        con.execute(f"drop database if exists {name} with (force)")
        con.execute(f"revoke publisher, app_user from {name} cascade")
        con.execute(f"drop role {name}")


@pytest.fixture
def empty(databases, database):
    with psycopg.connect(**databases[0], autocommit=True) as con:
        con.execute(f"drop database if exists {database[0]} with (force)")
        con.execute(f"create database {database[0]} owner {database[0]}")
    with serve(database[1]) as server:
        yield server


@pytest.fixture
def neon(empty):
    uploader.prepare(empty, None, ALL, demo=True)
    return empty


def look(url, query, *params):
    with psycopg.connect(url, autocommit=True, row_factory=dict_row) as con:
        cursor = con.execute(query, params)
        return cursor.fetchall() if cursor.description else []


def content(sql):
    return {t: sorted(json.dumps(r, default=str, sort_keys=True) for r in sql(f"select * from svc.{t}")) for t in TABLES}


def upload(world, neon):
    return uploader.upload({**world.admin, "options": "-c role=publisher"}, neon, ALL)


def same(world, neon):
    return content(world.sql) == content(lambda q: look(neon.url, q))


@pytest.fixture
def local(world):
    """이틀을 게시했고 격리한 행이 있는 로컬"""
    for s in world.schools.values():
        s.bad = {"GRADE": [BAD, {**BAD, "row_no": 4}], "EMPLOYMENT": [{**BAD, "column_name": None, "reason_code": "DUPLICATE_EXACT"}]}
    for day in (ONE, TWO):
        world.save(day)
        assert world.publish(day) == {"GAON": [], "NURI": []}
    return world


def test_pub37_same_as_local_without_students(local, neon):
    """지표, 상태, 이력이 로컬과 모두 같다. 학생 상세와 개인정보는 한 행도 올리지 않는다. 화면의 계정으로 읽힌다"""
    assert upload(local, neon) == {"GAON": (str(TWO), 2), "NURI": (str(TWO), 2)}
    assert same(local, neon) and all(content(local.sql).values())
    assert {t: look(neon.url, f"select count(*) n from svc.{t}")[0]["n"] for t in DETAIL} == dict.fromkeys(DETAIL, 0)      # NEO-04
    everything = json.dumps(content(lambda q: look(neon.url, q)), ensure_ascii=False)
    assert not any(p[k] and p[k] in everything for s in local.schools.values() for p in s.pii for k in ("student_key", "student_no", "full_name"))
    login, = neon.run("select user_id, university_id, role from svc.auth_lookup('demo:GAON', 'UNIV_ADMIN')")
    assert login[0]["university_id"] == "1" and login[0]["role"] == "UNIV_ADMIN"
    *_, runs, other = neon.run("set local role app_user", "select set_config('app.university_id', '1', true), set_config('app.role', 'UNIV_ADMIN', true)",
                               "select count(*) as n from svc.pipeline_run", "select count(*) as n from svc.metric_value where university_id <> 1")
    assert (runs[0]["n"], other[0]["n"]) == ("12", "0")


def test_pub38_uploading_again(local, neon):
    """다시 올려도 같고 지표를 다시 보내지 않는다. 그 뒤에 바뀐 것(재게시, 실패, 승인)도 똑같아진다"""
    upload(local, neon)
    first = max(neon.server.sizes)
    neon.server.sizes.clear()
    assert upload(local, neon) == {"GAON": (str(TWO), 0), "NURI": (str(TWO), 0)}
    assert same(local, neon) and max(neon.server.sizes) < first / 2
    # 같은 날 다시 게시, 다음 날 누리대 실패. 옛 게시는 지워진다
    run = local.schools["GAON"].save(TWO, "INDUSTRY", status="BLOCKED")["INDUSTRY"]
    assert local.publish(TWO) == {"GAON": [], "NURI": []}
    assert upload(local, neon) == {"GAON": (str(TWO), 1), "NURI": (str(TWO), 1)} and same(local, neon)
    assert look(neon.url, "select status from svc.pipeline_run where run_id = %s", run) == [{"status": "BLOCKED"}]
    local.ops.approve(run, "운영자", "확인함", datetime.now(KST))
    local.save(THREE, NURI="LMS")
    assert local.publish(THREE) == {"GAON": [], "NURI": ["LMS"]}
    assert upload(local, neon) == {"GAON": (str(THREE), 1), "NURI": (str(TWO), 0)} and same(local, neon)
    assert look(neon.url, "select status from svc.pipeline_run where run_id = %s", run) == [{"status": "ACCEPTED"}]
    # 로컬에서 90일이 지나 지운 이력은 함께 지운다
    local.sql("delete from svc.pipeline_run where as_of_date = %s", (ONE,))
    upload(local, neon)
    assert same(local, neon)


def test_pub39_nothing_changes_when_it_fails(local, neon):
    """도중에 실패하거나 올린 값이 다르면 모두 되돌아간다. 응답만 잃었으면 다시 실행해도 된다"""
    upload(local, neon)
    before = content(lambda q: look(neon.url, q))
    local.save(THREE)
    local.publish(THREE)
    look(neon.url, "create function svc.spoil() returns trigger language plpgsql as $$ begin new.value := new.value + 1; return new; end $$")
    look(neon.url, "create trigger spoil before insert on svc.metric_value for each row when (new.metric_code = 'EMP_RATE' and new.status = 'OK') execute function svc.spoil()")
    with pytest.raises(NeonError, match="metric_value: 로컬과 다름"):
        upload(local, neon)
    assert content(lambda q: look(neon.url, q)) == before
    look(neon.url, "drop trigger spoil on svc.metric_value")
    look(neon.url, "alter table svc.quarantine_item add constraint broken check (run_id is null) not valid")
    with pytest.raises(NeonError, match="^23514"):
        upload(local, neon)
    assert content(lambda q: look(neon.url, q)) == before
    look(neon.url, "alter table svc.quarantine_item drop constraint broken")
    keep, sent = neon.run, []

    def lose(*statements):
        neon.server.lose_answer = len(statements) > 5
        sent.append(len(statements))
        return keep(*statements)
    neon.run = lose
    with pytest.raises(NeonError, match="응답을 받지 못했습니다") as e:
        upload(local, neon)
    assert neon.url not in str(e.value) and "postgresql" not in str(e.value)
    neon.server.lose_answer, neon.run = False, keep
    assert same(local, neon)                                    # 응답은 잃었지만 올라갔다
    assert upload(local, neon) == {"GAON": (str(THREE), 0), "NURI": (str(THREE), 0)} and same(local, neon)


def test_pub38_publishing_or_uploading_at_the_same_time(local, neon, monkeypatch):
    """읽는 도중에 로컬에서 다시 게시해도 읽기 시작한 때의 내용만 올라간다. 올리기는 한 번에 하나만 한다"""
    before, changes = content(local.sql), uploader._Local.changes

    def publish_in_between(self, there):
        if self.releases == {r["release_id"] for r in local.sql("select release_id from svc.release where university_id = 1")}:
            found = changes(self, there)
            local.save(THREE)
            assert local.publish(THREE) == {"GAON": [], "NURI": []}
            return found
        return changes(self, there)
    monkeypatch.setattr(uploader._Local, "changes", publish_in_between)
    upload(local, neon)
    monkeypatch.undo()
    assert content(lambda q: look(neon.url, q)) == before != content(local.sql)

    with psycopg.connect(neon.url) as other, ThreadPoolExecutor() as pool:
        other.execute("select pg_advisory_xact_lock(%s, %s)", LOCK)
        waiting = pool.submit(upload, local, neon)
        with pytest.raises(TimeoutError):
            waiting.result(timeout=2)
        assert content(lambda q: look(neon.url, q)) == before
        other.rollback()
        waiting.result(timeout=30)
    assert same(local, neon)


def test_pub40_refused(world, local, empty):
    """준비하지 않은 DB, 구조가 다른 DB, 다른 프로젝트의 DB, 더 나중 기준일이 있는 DB에는 올리지 않는다"""
    with pytest.raises(UploadRefused, match="먼저 python -m pipeline.service_db --neon"):
        upload(local, empty)
    look(empty.url, "create table public.orders (id int)")
    with pytest.raises(UploadRefused, match="다른 표가 있는"):
        uploader.prepare(empty, None, ALL, reset=True)
    look(empty.url, "drop table public.orders")
    uploader.prepare(empty, None, ALL)
    uploader.prepare(empty, None, ALL)                          # 여러 번 실행해도 된다
    look(empty.url, "comment on schema svc is 'old'")
    with pytest.raises(service_db.SchemaChanged):
        uploader.prepare(empty, None, ALL)
    with pytest.raises(UploadRefused, match="구조가"):
        upload(local, empty)
    uploader.prepare(empty, None, ALL, reset=True)
    upload(local, empty)
    look(empty.url, "update svc.published_university set last_attempt_as_of = '2026-12-31' where university_id = 2")
    before = content(lambda q: look(empty.url, q))
    with pytest.raises(UploadRefused, match="누리대학교: Neon에는 이미 2026-12-31까지"):
        upload(local, empty)
    assert content(lambda q: look(empty.url, q)) == before


def test_pub40_not_the_owner(databases, database, empty):
    """RLS를 우회하지 못하는 역할로 만들면 로그인 함수가 0건을 돌려주므로 준비하지 않는다"""
    with psycopg.connect(**databases[0], autocommit=True) as con:
        con.execute(f"alter role {database[0]} nobypassrls")
        try:
            with pytest.raises(UploadRefused, match="소유자 역할의 주소가 아닙니다"):
                uploader.prepare(empty, None, ALL)
        finally:
            con.execute(f"alter role {database[0]} bypassrls")


def test_pub40_never_published(world, neon):
    with pytest.raises(UploadRefused, match="로컬에서 게시한 적이 없습니다"):
        upload(world, neon)


def test_failed_before_the_first_release(world, neon):
    """한 번도 성공하지 못한 대학은 실패했다고만 올라간다"""
    world.save(ONE, NURI="HAKSA")
    world.publish(ONE)
    assert upload(world, neon) == {"GAON": (str(ONE), 1), "NURI": (None, 0)} and same(world, neon)
