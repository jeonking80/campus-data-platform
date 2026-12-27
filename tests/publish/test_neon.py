"""로컬의 게시 결과를 Neon에 올리기 (PUB-37~40). Neon을 흉내 낸 서버로 확인한다"""
import json
import secrets
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime

import psycopg
import pytest
from psycopg.rows import dict_row

from fake_neon import serve
from pipeline import neon as uploader
from pipeline import service_db
from pipeline.neon import TABLES, Neon, NeonError, UploadRefused
from pipeline.publish import DETAIL, LOCK
from pipeline.sources import KST
from school import DAYS, UNIVS

ONE, TWO, THREE = DAYS[:3]
ALL = list(UNIVS.values())
CONTEXT = "select set_config('app.university_id', %s, true), set_config('app.role', %s, true), set_config('app.person_key', %s, true)"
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
        server.admin = databases[0]
        yield server


def prepare(neon, *args, **more):
    """Neon은 프로젝트마다 역할이 따로 있지만 시험들은 한 서버의 역할을 함께 쓴다. 역할을 함께 바꾸다 실패하지 않게 차례로 한다"""
    with psycopg.connect(**neon.admin, autocommit=True) as con:
        con.execute("select pg_advisory_lock(20263)")
        uploader.prepare(neon, *args, **more)


@pytest.fixture
def neon(empty):
    prepare(empty, None, ALL, demo=True)
    look(empty.url, "update svc.published_state set min_gap = '0'")
    return empty


def look(url, query, *params):
    with psycopg.connect(url, autocommit=True, row_factory=dict_row) as con:
        cursor = con.execute(query, params)
        return cursor.fetchall() if cursor.description else []


def content(sql):
    """화면에 보이는 내용. 학생 상세는 활성 슬롯의 것이고, 두 DB의 슬롯은 서로 다를 수 있어 이름을 뺀다"""
    active = "where slot = (select active_slot from svc.published_state)"
    found = {t: sql(f"select * from svc.{t} {active if t in DETAIL else ''}") for t in (*TABLES, *DETAIL)}
    return {t: sorted(json.dumps({k: v for k, v in r.items() if k != "slot"}, default=str, sort_keys=True) for r in rows) for t, rows in found.items()}


def upload(world, neon):
    return uploader.upload({**world.admin, "options": "-c role=publisher"}, neon, ALL)


def same(world, neon):
    return content(world.sql) == content(lambda q: look(neon.url, q))


@pytest.fixture
def local(world):
    """이틀을 게시했고 격리한 행이 있는 로컬"""
    for s in world.schools.values():
        # 담당이 모두 끝난 교수. 체험 계정으로 고르면 볼 학생이 없다
        past = s.add("professor", professor_key=str(uuid.uuid5(uuid.NAMESPACE_OID, f"{s.univ}PAST")), department_key="010", is_active=True)["professor_key"]
        for p in s.pii:
            s.add("advisor_assignment", student_key=p["student_key"], professor_key=past, started_on=date(2020, 3, 1), ended_on=date(2021, 2, 28))
        s.bad = {"GRADE": [BAD, {**BAD, "row_no": 4}], "EMPLOYMENT": [{**BAD, "column_name": None, "reason_code": "DUPLICATE_EXACT"}]}
    for day in (ONE, TWO):
        world.save(day)
        assert world.publish(day) == {"GAON": [], "NURI": []}
    return world


def test_pub37_same_as_local(local, neon):
    """지표, 상태, 이력, 학생 상세가 로컬과 모두 같다. 화면의 계정으로 읽히고, 체험 계정의 교수와 학생은 올린 사람과 이어진다"""
    assert upload(local, neon) == {"GAON": (str(TWO), 2), "NURI": (str(TWO), 2)}
    assert same(local, neon) and all(content(local.sql).values())
    # 개인정보는 정해 둔 표에만 있다
    rest = json.dumps({t: rows for t, rows in content(lambda q: look(neon.url, q)).items() if t in TABLES}, ensure_ascii=False)
    assert not any(p[k] and p[k] in rest for s in local.schools.values() for p in s.pii for k in ("student_key", "student_no", "full_name"))
    people = {(r["university_id"], r["role"]): str(r["person_key"]) for r in look(neon.url, "select * from svc.user_account where person_key is not null")}
    assert people.keys() == {(u.id, role) for u in ALL for role in ("PROFESSOR", "STUDENT")}
    for univ in (1, 2):
        _, _, mine, _, advised = neon.run("set local role app_user", (CONTEXT, (str(univ), "STUDENT", people[univ, "STUDENT"])), "select student_key from svc.student",
                                     (CONTEXT, (str(univ), "PROFESSOR", people[univ, "PROFESSOR"])), ("select count(*) as n, bool_or(student_key = %s) as mine from svc.student", (people[univ, "STUDENT"],)))
        assert [r["student_key"] for r in mine] == [people[univ, "STUDENT"]] and advised[0]["mine"] == "t" and int(advised[0]["n"]) > 1
    *_, login = neon.run("set local role app_user", "select svc.start_session('demo:GAON', 'UNIV_ADMIN', sha256('token'))", "select university_id, role from svc.session_lookup(sha256('token'))")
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
        neon.server.lose_answer = "select svc.purge_logs()" in statements        # 비우기가 아니라 넣고 전환하는 요청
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


def between(monkeypatch, action):
    """로컬을 읽은 뒤, Neon에 보내기 직전에 action을 한 번 실행한다"""
    keep, calls = uploader._remote, []

    def remote(neon, univs):
        found = keep(neon, univs)
        if not calls:
            calls.append(1)
            run, neon.run = neon.run, None

            def then_run(*statements):
                neon.run = run
                action()
                return run(*statements)
            neon.run = then_run
        return found
    monkeypatch.setattr(uploader, "_remote", remote)


@pytest.mark.parametrize("day", (TWO, THREE))
def test_pub38_older_result_does_not_come_back(local, neon, monkeypatch, day):
    """옛 결과를 읽어 둔 실행이, 새 결과를 올린 실행보다 늦게 잠금을 얻으면 올리지 않는다. 같은 기준일을 다시 게시한 것도 같다"""
    upload(local, neon)

    def newer():
        local.save(day)
        assert local.publish(day) == {"GAON": [], "NURI": []}
        with serve(neon.url) as other:
            assert upload(local, other) == {"GAON": (str(day), 1), "NURI": (str(day), 1)}
    between(monkeypatch, newer)
    with pytest.raises(UploadRefused, match=f"가온대학교: Neon에 더 새로운 결과가 있어 올리지 않았습니다 .{day} 기준"):
        upload(local, neon)
    assert same(local, neon)


def test_pub38_same_result_twice_at_once(local, neon, monkeypatch):
    """같은 결과를 두 곳에서 함께 올리면 늦은 쪽은 멈추고, 다시 실행하면 바꿀 것이 없다. 비우기 전이든 뒤든 화면의 슬롯은 건드리지 않는다"""
    def first():
        with serve(neon.url) as other:
            upload(local, other)
    between(monkeypatch, first)
    with pytest.raises(UploadRefused, match="다시 실행하세요"):
        upload(local, neon)
    assert same(local, neon)
    look(neon.url, "delete from svc.student_pii where slot = (select active_slot from svc.published_state)")        # 다시 넣어야 하게 만든다
    monkeypatch.undo()
    keep = neon.run

    def run(*statements):
        if "select svc.purge_logs()" in statements:
            neon.run = keep
            first()
        return keep(*statements)
    neon.run = run
    with pytest.raises(UploadRefused, match="다시 실행하세요"):
        upload(local, neon)
    assert same(local, neon) and upload(local, neon) and same(local, neon)


def test_pub41_details_only_when_changed(local, neon):
    """학생 상세는 바뀌었을 때만 보내고, 넣다가 실패하면 화면은 옛 슬롯을 그대로 본다"""
    upload(local, neon)
    slot = lambda: look(neon.url, "select active_slot from svc.published_state")[0]["active_slot"]  # noqa: E731
    before, active, big = content(lambda q: look(neon.url, q)), slot(), max(neon.server.sizes)
    neon.server.sizes.clear()
    upload(local, neon)
    assert slot() == active and max(neon.server.sizes) < big / 2
    local.grow()
    local.save(THREE)
    assert local.publish(THREE) == {"GAON": [], "NURI": []}
    look(neon.url, "create function svc.spoil() returns trigger language plpgsql as $$ begin new.full_name := '다른 이름'; return new; end $$")
    look(neon.url, "create trigger spoil before insert on svc.student_pii for each row execute function svc.spoil()")
    with pytest.raises(NeonError, match="student_pii: 로컬과 다름"):
        upload(local, neon)
    assert slot() == active and content(lambda q: look(neon.url, q)) == before
    look(neon.url, "drop trigger spoil on svc.student_pii")
    upload(local, neon)
    assert slot() != active and same(local, neon)
    look(neon.url, "update svc.published_state set min_gap = '1 hour'")     # 방금 전환했으면 옛 슬롯을 읽는 사람이 있을 수 있다
    look(neon.url, "delete from svc.grade_score")
    with pytest.raises(UploadRefused, match="^전환 후 .*슬롯을 비울 수 없습니다"):
        upload(local, neon)


@pytest.mark.parametrize("counted, other", (("lms_enrollment", "internship"), ("internship", "lms_enrollment")))
def test_pub37_demo_people_from_the_visible_slot(local, counted, other):
    """체험 계정으로 고를 학생은 화면에 보이는 슬롯의 내역만 세어 정한다. 쉬는 슬롯까지 세면 로컬과 Neon이 다른 학생을 고른다"""
    slot = local.sql("select active_slot from svc.published_state")[0]["active_slot"]
    local.sql(f"delete from svc.{other} where university_id = 1")
    before = local.sql(service_db.PICK, (1,))[0]
    # 고른 학생의 내역이 보이는 슬롯에서는 없어지고 쉬는 슬롯에만 남는다
    local.sql(f"delete from svc.{counted} where university_id = 1 and (slot = %s) = (student_key = %s)", (slot, before["student_key"]))
    left = local.sql(f"""select t.student_key, count(*) n from svc.{counted} t join svc.advisor_assignment a using (slot, university_id, student_key)
                         where slot = %s and university_id = 1 and a.professor_key = %s and a.ended_on is null group by 1 order by 2 desc, 1 limit 1""", (slot, before["professor_key"]))
    assert left and local.sql(service_db.PICK, (1,)) == [{"professor_key": before["professor_key"], "student_key": left[0]["student_key"]}]


def test_pub41_slot_is_read_or_switched(local, neon, monkeypatch):
    """올리는 사이에 전환됐으면 같은 슬롯으로 돌아왔어도 멈춘다. 쉬는 슬롯을 읽는 사람이 있으면 이유를 알린다"""
    upload(local, neon)
    between(monkeypatch, lambda: look(neon.url, "update svc.published_state set switched_at = now()"))
    with pytest.raises(UploadRefused, match="다시 실행하세요"):
        upload(local, neon)
    monkeypatch.undo()
    look(neon.url, "delete from svc.grade_score")
    with psycopg.connect(neon.url) as reader:
        reader.execute("select count(*) from svc.student")
        with pytest.raises(UploadRefused, match="조회가 끝나지 않아"):
            upload(local, neon)
    upload(local, neon)
    assert same(local, neon)


def test_pub38_emptied_meanwhile(local, neon, monkeypatch):
    """올리는 사이에 --reset으로 비웠으면 일부만 올라가지 않는다. 다시 실행하면 된다"""
    upload(local, neon)

    def empty_it():
        with serve(neon.url) as other:
            other.admin = neon.admin
            prepare(other, None, ALL, reset=True)
    between(monkeypatch, empty_it)
    with pytest.raises(UploadRefused, match="다시 실행하세요"):
        upload(local, neon)
    assert all(look(neon.url, f"select count(*) n from svc.{t}") == [{"n": 0}] for t in TABLES)
    upload(local, neon)
    assert same(local, neon)


def test_pub38_sends_only_what_is_missing(local, neon):
    """이미 올린 연도별 건수와 격리 목록은 다시 보내지 않는다. 목록이 나중에 생긴 실행의 것은 보낸다"""
    upload(local, neon)
    keep, sent = neon.run, {}

    def watch(*statements):
        for s in statements:
            if isinstance(s, tuple) and "jsonb_populate_recordset" in s[0]:
                table = s[0].split("svc.")[1].split()[0]
                sent[table] = sent.get(table, 0) + len(json.loads(s[1][0]))
        return keep(*statements)
    neon.run = watch
    upload(local, neon)
    assert sent == {"release": 0, "metric_value": 0, "published_university": 2, "pipeline_run": 24, "pipeline_year_count": 0, "quarantine_item": 0}
    look(neon.url, "delete from svc.quarantine_item where run_id in (select run_id from svc.pipeline_run where source_code = 'EMPLOYMENT')")
    look(neon.url, "update svc.pipeline_run set quarantine_listed = false where source_code = 'EMPLOYMENT'")
    sent.clear()
    upload(local, neon)
    assert sent["quarantine_item"] == 4 and same(local, neon)


@pytest.mark.parametrize("broken, message", (
    ((200, b'{"results": [', 500), "응답을 받지 못했습니다 .IncompleteRead"), ((200, b"<html>", 6), "응답을 받지 못했습니다 .JSONDecodeError"), ((200, b"[]", 2), "응답을 받지 못했습니다"),
    ((503, '{"msg": "잠시 뒤에"}'.encode(), 24), "^503 잠시 뒤에$"), ((502, b"<html>", 6), "^HTTP 502$"), ((502, b"<", 6), "^HTTP 502$"), ((500, b"[]", 2), "^HTTP 500$")))
def test_pub39_strange_answers(empty, broken, message):
    """도중에 잘린 응답, JSON이 아닌 응답, DB 앞의 서버가 거부한 응답도 이유를 알린다"""
    empty.server.broken = broken
    with pytest.raises(NeonError, match=message) as e:
        empty.run("select 1")
    assert "postgresql" not in str(e.value)


def test_pub39_error_at_commit(neon):
    """커밋할 때 검사하는 제약에 걸려도 이유를 알리고 되돌아간다"""
    twice = [f"insert into svc.release (release_id, university_id, as_of_date) values ('{r}', 1, '2026-12-19')" for r in "AB"]
    with pytest.raises(NeonError, match="^23505"):
        neon.run(*twice)
    assert look(neon.url, "select count(*) n from svc.release") == [{"n": 0}]


@pytest.mark.parametrize("url", ("ep-example.aws.neon.tech/neondb", "https://ep-example.aws.neon.tech", "postgresql:///neondb"))
def test_pub40_not_an_address(url):
    with pytest.raises(UploadRefused, match="모양이 아닙니다") as e:
        Neon(url)
    assert url not in str(e.value)


def test_pub40_refused(world, local, empty):
    """준비하지 않은 DB, 구조가 다른 DB, 다른 프로젝트의 DB, 더 나중 기준일이 있는 DB에는 올리지 않는다"""
    with pytest.raises(UploadRefused, match="먼저 python -m pipeline.service_db --neon"):
        upload(local, empty)
    look(empty.url, "create table public.orders (id int)")
    with pytest.raises(UploadRefused, match="다른 표가 있는"):
        prepare(empty, None, ALL, reset=True)
    look(empty.url, "drop table public.orders")
    prepare(empty, None, ALL)
    prepare(empty, None, ALL)                          # 여러 번 실행해도 된다
    docs = "select * from svc.regulation_doc order by university_id, title, location"
    assert look(empty.url, docs) == world.sql(docs) != []
    look(empty.url, "comment on schema svc is 'old'")
    with pytest.raises(service_db.SchemaChanged):
        prepare(empty, None, ALL)
    with pytest.raises(UploadRefused, match="구조가"):
        upload(local, empty)
    prepare(empty, None, ALL, reset=True)
    upload(local, empty)
    look(empty.url, "update svc.published_university set last_attempt_as_of = '2026-12-31' where university_id = 2")
    before = content(lambda q: look(empty.url, q))
    with pytest.raises(UploadRefused, match="누리대학교: Neon에 더 새로운 결과가 있어 올리지 않았습니다 .2026-12-31 기준"):
        upload(local, empty)
    assert content(lambda q: look(empty.url, q)) == before


def test_pub40_not_the_owner(databases, database, empty):
    """RLS를 우회하지 못하는 역할로 만들면 로그인 함수가 0건을 돌려주므로 준비하지 않는다"""
    with psycopg.connect(**databases[0], autocommit=True) as con:
        con.execute(f"alter role {database[0]} nobypassrls")
        try:
            with pytest.raises(UploadRefused, match="소유자 역할의 주소가 아닙니다"):
                prepare(empty, None, ALL)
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
