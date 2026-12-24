"""수집기 전체 흐름: 실제 Oracle, LMS DB, 저장소의 수집기 키를 쓴다 (COL-02, COL-10, COL-11과 7일치 증분 수집)
원천의 GAON, NURI 스키마를 지우지 않도록 TEST_로 시작하는 스키마를 만들어 쓰고 끝나면 지운다."""
import io
import json
import secrets
from contextlib import contextmanager
from dataclasses import replace
from datetime import date, datetime, timedelta

import oracledb
import psycopg
import pyarrow.parquet as pq
import pytest

import spec_check as spec
from conftest import ENV, error_code, s3_client
from generator import load
from generator.__main__ import generate
from generator.timeline import DAYS, collected_at
from pipeline import ops, settings
from pipeline.raw import RawRun
from pipeline.runner import Clock, Runner
from pipeline.sources import KST, SOURCES, Oracle, Postgres, SourceUnavailable, Window, read_database

pytestmark = pytest.mark.local
UNIVS = ("GAON", "NURI")
LAST = date(2026, 12, 23)


class Storage:
    """수집기 키로 저장하되 시험용 경로 아래에 둔다"""
    def __init__(self, prefix):
        self.client, self.prefix = s3_client("COLLECTOR"), prefix

    def put_object(self, Key, **kwargs):
        return self.client.put_object(Key=self.prefix + Key, **kwargs)

    def get_object(self, Bucket, Key):
        return self.client.get_object(Bucket=Bucket, Key=self.prefix + Key)

    def table(self, collected, name):
        body = self.client.get_object(Bucket="lake-raw", Key=f"{self.prefix}{collected.prefix}{name}.parquet")["Body"].read()
        return pq.read_table(io.BytesIO(body)).to_pylist()


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    folder = tmp_path_factory.mktemp("data")
    generate(folder, ("CLEAN", "DAYS"))
    return folder


@pytest.fixture(scope="module")
def ops_db():
    admin = settings.postgres(ENV, "SERVICE_PORT", 5434, dbname="postgres", user="postgres", password=ENV["SERVICE_ADMIN_PASSWORD"])
    name = f"test_{secrets.token_hex(4)}"
    yield ops.Ops(ops.prepare(admin, name, secrets.token_hex(8)))
    with psycopg.connect(**admin, autocommit=True) as con:
        con.execute(f"drop database {name} with (force)")
        con.execute(f"drop role {name}")


@pytest.fixture(scope="module", autouse=True)
def drop_test_schemas():
    """TEST_ 스키마는 하나뿐이라 두 시험을 함께 돌리면 데이터가 섞인다. 다른 시험이 쓰고 있으면 시작하지 않는다"""
    with load.lms_admin(ENV) as only:
        if not only.execute("select pg_try_advisory_lock(20264)").fetchone()[0]:
            pytest.fail("다른 로컬 시험이 TEST_ 스키마를 쓰고 있습니다. 끝난 뒤 다시 실행하세요")
        only.commit()
        yield
        remove_test_schemas()


def remove_test_schemas():
    with load.oracle_admin(ENV) as oracle, load.lms_admin(ENV) as lms:
        for name in (f"TEST_{u}" for u in UNIVS):
            for user in (f"{name}_HAKSA", load.reader(name)):
                oracle.cursor().execute(f"drop user if exists {user} cascade")
            lms.execute(f"drop schema if exists {name} cascade")
            if lms.execute("select 1 from pg_roles where rolname = %s", (load.reader(name).lower(),)).fetchone():
                lms.execute(f"drop owned by {load.reader(name)}")
                lms.execute(f"drop role {load.reader(name)}")


def runner_for(univ, ops_db, storage, inbox, day, known=None):
    name, collected = f"TEST_{univ}", {}
    university = replace(settings.universities()[univ], code=name)
    clock = Clock(now=lambda: collected_at(day[0]).replace(tzinfo=KST))
    with psycopg.connect(**ops_db.login) as con:
        con.execute("delete from pipeline_run where university_id = %s", (university.id,))
    runner = Runner(university, ops_db, storage, Oracle(**load.haksa_login(ENV, name), schema=university.haksa_schema),
                    Postgres(load.lms_login(ENV, name), university.lms_schema), inbox,
                    lambda source, c: collected.update({source: c}) or "ACCEPTED", known, clock)
    return runner, collected


@pytest.mark.parametrize("univ", UNIVS)
def test_clean_set_is_collected_exactly(data, ops_db, admin, prefix, tmp_path, univ):
    """모든 표의 모든 값이 생성한 파일과 같다. COL-02의 CHAR 공백, NULL, 한글, DATE가 여기에 들어 있다"""
    load.load(data / "CLEAN", univ, ENV, inbox=tmp_path, name=f"TEST_{univ}")
    storage = Storage(prefix)
    runner, collected = runner_for(univ, ops_db, storage, tmp_path, [LAST])
    assert set(runner.run_day(LAST).values()) == {"ACCEPTED"}
    original = spec.read_university(data / "CLEAN" / univ, univ)
    for source, tables in SOURCES.items():
        manifest = json.loads(storage.client.get_object(Bucket="lake-raw", Key=prefix + collected[source].prefix + "manifest.json")["Body"].read())
        for t in tables:
            def normal(rows):
                # 날짜만 있는 값은 원천의 자료형에 따라 0시가 붙고, LMS의 시각에는 시간대가 붙는다
                return sorted(tuple((r[c] or "").removesuffix(" 00:00:00").removesuffix("+09:00") if source != "EMPLOYMENT" else r[c] for c in t.columns) for r in rows)
            found = storage.table(collected[source], t.name)
            assert manifest["files"][f"{t.name}.parquet"]["rows"] == len(found) == len(original[t.name])
            if t.name == "GRADE":       # 87.0은 Oracle에서 87이 된다
                for r in original[t.name]:
                    r["SCORE"] = r["SCORE"].removesuffix(".0")
            assert normal(found) == normal(original[t.name]), t.name


@pytest.mark.parametrize("univ", UNIVS)
def test_seven_days(data, ops_db, admin, prefix, tmp_path, univ):
    """날마다 읽은 행이, 설계서의 증분 규칙을 따로 구현한 검산과 같다. 일요일의 전체 키 대조와 삭제도 포함한다"""
    name, folder = f"TEST_{univ}", data / "DAYS" / univ
    initial = spec.read_university(folder, univ, databases=("initial/haksa", "initial/lms"))
    events = spec.read_events(folder / "events.jsonl")
    tables = {t.name: t for s in ("HAKSA_GRADE", "LMS_ENROLL") for t in SOURCES[s]}
    expected = {t: spec.collect_days(initial, events, t, DAYS) for t in tables}
    load.load(data / "DAYS", univ, ENV, DAYS[0], tmp_path, name)
    storage, today = Storage(prefix), [DAYS[0]]

    def known(source, day):
        zone = "" if source == "HAKSA_GRADE" else "+09:00"
        return {t.name: {k: r[t.modified] + zone for k, (_, r) in expected[t.name][0][day.isoformat()].items()} for t in SOURCES[source]}

    runner, collected = runner_for(univ, ops_db, storage, tmp_path, today, known)
    with load.oracle_admin(ENV) as oracle, load.lms_admin(ENV) as lms:
        for previous, day in zip((None, *DAYS), DAYS):
            today[0] = day
            if previous:
                load.apply_events(oracle, lms, name, load.events_between(folder, collected_at(previous), collected_at(day)))
            for source in ("HAKSA_GRADE", "LMS_ENROLL"):
                assert runner.run_source(source, day) == "ACCEPTED"
                for t in SOURCES[source]:
                    states, reads, late = expected[t.name]
                    found = [r[t.keys[0]] for r in storage.table(collected[source], t.name)]
                    want = reads[day.isoformat()] | (late if day.weekday() == 6 else set())
                    assert len(found) == len(set(found)) and set(found) == want, (t.name, day)
                    if day.weekday() == 6:
                        keys = {r[t.keys[0]] for r in storage.table(collected[source], f"{t.name}_KEYS")}
                        before = states[(day - timedelta(days=1)).isoformat()]
                        assert before.keys() - keys == before.keys() - states[day.isoformat()].keys()       # 삭제된 행
    assert len(expected["GRADE"][2]) == 2


@pytest.fixture(scope="module")
def haksa(data, tmp_path_factory):
    load.load(data / "CLEAN", "GAON", ENV, inbox=tmp_path_factory.mktemp("inbox"), name="TEST_GAON")
    load.load(data / "CLEAN", "NURI", ENV, inbox=tmp_path_factory.mktemp("inbox"), name="TEST_NURI")
    return load.haksa_login(ENV, "TEST_GAON")


def test_col10_haksa_reader_is_read_only(haksa):
    with oracledb.connect(**haksa) as con, con.cursor() as cur:
        assert cur.execute("select max(length(dept_cd)) from test_gaon_haksa.student").fetchone() == (6,)      # 실제로 공백이 붙어 있다
        for statement in ("insert into test_gaon_haksa.course values ('X', 'x', 1)", "update test_gaon_haksa.grade set score = 0",
                          "delete from test_gaon_haksa.student", "select * from test_gaon_haksa.dept for update",
                          "create table t (a number)", "select * from test_nuri_haksa.dept"):
            with pytest.raises(oracledb.DatabaseError) as error:
                cur.execute(statement)
            assert error.value.args[0].full_code in ("ORA-01031", "ORA-41900", "ORA-00942"), statement


def test_col10_lms_reader_is_read_only(haksa):
    """적재기가 실제로 만든 LMS 계정"""
    with psycopg.connect(**load.lms_login(ENV, "TEST_GAON"), autocommit=True) as con:
        assert con.execute("select count(*) from test_gaon.course").fetchone() == (30,)
        for statement in ("insert into test_gaon.course values (0, 'x')", "delete from test_gaon.course", "select * from test_gaon.course for update",
                          "select * from test_gaon.course for share", "select * from test_nuri.course", "create table public.t (a int)"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                con.execute(statement)


def test_haksa_snapshot_is_consistent(haksa):
    """성적을 읽은 뒤 키 목록을 읽기 전에 다른 접속에서 지워도, 같은 시점의 결과가 나온다"""
    class Deleting(Oracle):
        @contextmanager
        def snapshot(self):
            with super().snapshot() as query, load.oracle_admin(ENV) as other:
                def then_delete(sql, params=()):
                    rows = query(sql, params)
                    other.cursor().execute("delete from test_gaon_haksa.grade where grade_id <= 10")
                    other.commit()
                    return rows
                yield then_delete

    window = Window(datetime(2020, 1, 1, tzinfo=KST), datetime(2027, 1, 1, tzinfo=KST))
    found = read_database(Deleting(**haksa, schema="TEST_GAON_HAKSA"), SOURCES["HAKSA_GRADE"], window, {})
    assert {r[1] for r in found.rows["GRADE"]} == {k for k, _ in found.keys["GRADE"]} >= {"1", "10"}


def test_recently_changed_table_is_retried(haksa):
    """표 구조가 방금 바뀌면 Oracle이 읽기를 거부한다. 잠시 뒤에 풀리므로 재시도할 오류로 알린다"""
    db = Oracle(**haksa, schema="TEST_GAON_HAKSA")
    with load.oracle_admin(ENV) as other, pytest.raises(SourceUnavailable, match="방금 바뀜"):
        with db.snapshot() as query:
            other.cursor().execute("create table test_gaon_haksa.added as select * from test_gaon_haksa.dept")
            other.cursor().execute("grant read on test_gaon_haksa.added to test_gaon_reader")
            query("select * from test_gaon_haksa.added")


def test_col11_collector_never_overwrites(admin, prefix):
    storage = Storage(prefix)
    RawRun(storage, "LMS", "GAON", LAST, "same").put("a.parquet", b"first")
    again = RawRun(storage, "LMS", "GAON", LAST, "same")
    assert error_code(again.put, name="a.parquet", body=b"second") == "PreconditionFailed"
