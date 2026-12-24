"""실행 순서, 재시도, 잠금, 증분 범위 (COL-06~09, COL-12~14)"""
import logging
import threading
from contextlib import contextmanager
from datetime import date, timedelta

import oracledb
import psycopg
import pytest

from harness import ROWS, World, employment_csv, enroll, kst, put_employment, put_industry, workbook
from pipeline import ops as ops_module
from pipeline.publish import choose
from pipeline.runner import DEPENDS
from pipeline.sources import SOURCES, Postgres, SourceUnavailable

DAY = date(2026, 12, 23)


def ids(world, table="LMS_ENROLLMENT"):
    return [int(r["enrollment_id"]) for r in world.table(table)]


# ── 재시도 ────────────────────────────────────────────

def test_col06_gives_up_after_three_retries(world):
    world.haksa.failures = 99
    assert world.run("HAKSA", DAY) == "FAILED"
    run = world.last("HAKSA")
    assert world.clock.waits == [60, 300, 900] and world.haksa.calls == 4
    assert (run["failure"], run["retries"]) == ("SOURCE_UNAVAILABLE", 3) and world.storage.files == {}


def test_col07_recovers_on_second_retry(world):
    world.haksa.failures = 2
    assert world.run("HAKSA", DAY) == "ACCEPTED"
    assert world.clock.waits == [60, 300] and world.last("HAKSA")["retries"] == 2


def test_real_connection_error_is_retried(world, pg):
    world.runner.lms = Postgres({**pg["reader"], "port": 1}, "gaon")
    assert world.run("LMS", DAY) == "FAILED" and world.last("LMS")["failure"] == "SOURCE_UNAVAILABLE"
    assert len(world.clock.waits) == 3


def test_broken_connection_is_unavailable(pg, lms):
    db = Postgres(pg["reader"], "gaon")
    with pytest.raises(SourceUnavailable, match="끊어짐"):
        with db.snapshot() as query:
            (pid,), = query("select pg_backend_pid()")
            lms.execute("select pg_terminate_backend(%s)", (int(pid),))
            query("select 1")


def test_unexpected_error_is_not_retried_or_leaked(world, lms, caplog):
    """원천의 구조가 바뀐 경우. 다시 해도 같으므로 재시도하지 않고, 원래 값이 든 문구를 남기지 않는다"""
    world.verdict["LMS"] = ValueError("2022010001 김가온")
    with caplog.at_level(logging.DEBUG):
        assert world.run("LMS", DAY) == "FAILED"
    run = world.last("LMS")
    assert run["failure"] == "ERROR" and run["failure_detail"].startswith("ValueError (harness.py:") and world.clock.waits == []
    assert "2022010001" not in run["failure_detail"] + caplog.text and "김가온" not in caplog.text


@pytest.mark.parametrize("error", (oracledb.InterfaceError("2022010001"), oracledb.DatabaseError(), psycopg.DataError("2022010001")))
def test_unusual_driver_error_is_recorded(world, caplog, error):
    """오류 번호가 없는 드라이버 예외도 실패로 기록한다"""
    world.verdict["LMS"] = error
    assert world.run("LMS", DAY) == "FAILED"
    assert world.last("LMS")["failure_detail"].startswith(type(error).__name__) and "2022010001" not in world.last("LMS")["failure_detail"] + caplog.text


def test_changed_structure_records_error_number(world, lms):
    lms.execute("alter table gaon.program rename column year to year_no")
    try:
        assert world.run("LMS", DAY) == "FAILED"
    finally:
        lms.execute("alter table gaon.program rename column year_no to year")
    assert world.last("LMS")["failure_detail"].startswith("UndefinedColumn 42703 (") and world.clock.waits == []


# ── 순서 ─────────────────────────────────────────────

def test_col13_haksa_failure_stops_the_rest(world):
    put_employment(world, employment_csv(ROWS))
    world.haksa.failures = 99
    first = world.runner.run_day(DAY)
    assert first == {"HAKSA": "FAILED", **{s: "NOT_STARTED" for s in DEPENDS if s != "HAKSA"}} and choose(world.ops, 1, DAY) == ({}, ["HAKSA"])
    assert all(world.last(s) is None for s in DEPENDS if s != "HAKSA")
    world.haksa.failures = 0
    second = world.runner.run_day(DAY)
    assert second == {**{s: "ACCEPTED" for s in DEPENDS}, "INDUSTRY": "NO_NEW_FILE"} and choose(world.ops, 1, DAY)[1] == []


def test_col14_lms_failure_stops_only_enrollment(world):
    put_employment(world, employment_csv(ROWS))
    world.verdict["LMS"] = RuntimeError()
    first = world.runner.run_day(DAY)
    assert first == {"HAKSA": "ACCEPTED", "HAKSA_GRADE": "ACCEPTED", "LMS": "FAILED", "LMS_ENROLL": "NOT_STARTED", "EMPLOYMENT": "ACCEPTED", "INDUSTRY": "NO_NEW_FILE"}
    assert choose(world.ops, 1, DAY)[1] == ["LMS"]
    world.verdict.clear()
    done = len(world.processed)
    world.runner.run_day(DAY)
    assert [s for s, _ in world.processed[done:]] == ["LMS", "LMS_ENROLL"]      # 이미 승인된 원천은 다시 하지 않는다


def test_locked_parent_without_history(world):
    """뒤 원천만 실행된 적이 있고 앞 원천은 다른 곳에서 처음 실행 중인 경우"""
    world.run("LMS_ENROLL", DAY)
    with world.ops.lock(1, "HAKSA"):
        results = world.runner.run_day(DAY)
    assert results["HAKSA"] == "LOCKED" and results["LMS_ENROLL"] == "NOT_STARTED"


def test_blocked_source_waits_for_operator(world):
    world.verdict["LMS"] = "BLOCKED"
    assert world.runner.run_day(DAY)["LMS_ENROLL"] == "NOT_STARTED"
    world.verdict.clear()
    done = len(world.processed)
    results = world.runner.run_day(DAY)
    assert results["LMS"] == "BLOCKED" and "LMS" not in [s for s, _ in world.processed[done:]]
    assert world.runner.run_day(DAY, recollect=["LMS"])["LMS_ENROLL"] == "ACCEPTED"


def test_recollect_runs_following_sources_again(world):
    world.runner.run_day(DAY)
    done = len(world.processed)
    world.runner.run_day(DAY, recollect=["LMS"])
    assert [s for s, _ in world.processed[done:]] == ["LMS", "LMS_ENROLL"]


@pytest.mark.parametrize("source, following", (("LMS", ["LMS_ENROLL"]), ("HAKSA", ["HAKSA_GRADE", "LMS", "LMS_ENROLL", "EMPLOYMENT", "INDUSTRY"])))
@pytest.mark.parametrize("trouble", ("FAILED", "BLOCKED"))
def test_following_sources_run_after_recollect_recovers(world, pg, source, following, trouble):
    """모두 승인된 날에 앞 원천을 다시 수집하다 실패하거나 중단된 경우. 복구하면 옛 결과로 남은 뒤 원천도 다시 실행한다"""
    put_employment(world, employment_csv(ROWS))
    put_industry(world, workbook())
    assert set(world.runner.run_day(DAY).values()) == {"ACCEPTED"}
    world.verdict[source] = RuntimeError() if trouble == "FAILED" else "BLOCKED"
    results = world.runner.run_day(DAY, recollect=[source])
    assert results[source] == trouble and all(results[s] == "NOT_STARTED" for s in following)
    world.verdict.clear()
    done = len(world.processed)
    if trouble == "BLOCKED":            # 운영자가 승인
        with psycopg.connect(**pg["ops"]) as con:
            con.execute("update pipeline_run set status = 'ACCEPTED' where run_id = %s", (world.last(source)["run_id"],))
    assert set(world.runner.run_day(DAY).values()) == {"ACCEPTED"}
    assert [s for s, _ in world.processed[done:]] == ([source] if trouble == "FAILED" else []) + following
    done = len(world.processed)
    world.runner.run_day(DAY)
    assert len(world.processed) == done             # 다 맞춰졌으면 더 실행하지 않는다


@pytest.mark.parametrize("recollect", ("HAKSA_GRADE", ["LMS", "없는 원천"]))
def test_recollect_rejects_wrong_names(world, recollect):
    with pytest.raises(ValueError, match="원천 이름"):
        world.runner.run_day(DAY, recollect=recollect)
    assert world.last("HAKSA") is None


def test_dates(world):
    """끝나지 않은 기준일과, 더 최근 기준일이 승인된 뒤의 과거 기준일은 수집하지 않는다"""
    world.run("LMS", DAY)
    with pytest.raises(ValueError, match="과거 기준일"):
        world.run("LMS", DAY - timedelta(days=1))
    world.clock.time = kst(2026, 12, 24, 23, 59, 59)
    with pytest.raises(ValueError, match="끝나지 않아"):
        world.runner.run_source("LMS", date(2026, 12, 24))


# ── 잠금 ─────────────────────────────────────────────

def test_col08_col09_lock(world, pg, tmp_path):
    """실행 중에 같은 대학·원천을 다시 부르면 기준일이 달라도 시작하지 않는다. 다른 대학은 진행한다"""
    started, release, results = threading.Event(), threading.Event(), {}
    world.runner.process = lambda *_: started.set() or release.wait(20) and "ACCEPTED"
    thread = threading.Thread(target=lambda: results.update(first=world.run("LMS", DAY)))
    thread.start()
    try:
        assert started.wait(20)
        same, other = World(pg, tmp_path), World(pg, tmp_path, "NURI")
        assert same.run("LMS", DAY) == "LOCKED" and same.run("LMS", DAY + timedelta(days=1)) == "LOCKED"
        assert same.run("HAKSA", DAY) == "ACCEPTED" and other.run("LMS", DAY) == "ACCEPTED"
        assert same.last("LMS")["status"] == "RUNNING"          # 실행 중인 기록을 건드리지 않는다
    finally:
        release.set()
        thread.join()
    assert results == {"first": "ACCEPTED"} and same.run("LMS", DAY + timedelta(days=1)) == "ACCEPTED"


def test_dead_run_is_marked_interrupted(world):
    with world.ops.lock(1, "LMS") as lock:
        run_id = world.ops.start(lock, 1, "LMS", DAY, world.clock.now(), None)      # 프로그램이 죽어 실행 중으로 남은 기록
    assert world.run("LMS", DAY) == "ACCEPTED" and world.ops.get(run_id)["failure"] == "INTERRUPTED"


def test_ops_rejects_impossible_records(world, pg):
    with world.ops.lock(1, "LMS") as lock:
        run_id = world.ops.start(lock, 1, "LMS", DAY, world.clock.now(), None)
        with pytest.raises(psycopg.errors.UniqueViolation):
            world.ops.start(lock, 1, "LMS", DAY, world.clock.now(), None)
    with pytest.raises(psycopg.errors.CheckViolation):              # 원본을 저장하지 않은 승인
        world.ops.update(run_id, status="ACCEPTED", finished_at=world.clock.now())
    world.ops.update(run_id, status="FAILED", failure="ERROR", finished_at=world.clock.now())
    with pytest.raises(RuntimeError, match="이미 끝난"):
        world.ops.update(run_id, retries=1)
    ops_module.prepare({**pg["owner"], "dbname": "postgres"}, pg["ops"]["dbname"], pg["ops"]["password"])       # 다시 준비해도 기록이 남는다
    assert world.ops.get(run_id)["status"] == "FAILED"


# ── 증분 범위 ──────────────────────────────────────────

def test_col12_midnight_boundary(world, lms):
    enroll(lms, 1, kst(2026, 12, 23, 23, 59, 59))
    enroll(lms, 2, kst(2026, 12, 24))
    assert world.run("LMS_ENROLL", DAY) == "ACCEPTED" and ids(world) == [1]
    world.run("LMS_ENROLL", DAY + timedelta(days=1))
    assert ids(world) == [1, 2]


def test_overlap_start_is_included(world, lms):
    world.run("LMS_ENROLL", date(2026, 12, 21))         # 월요일. 다음 범위는 19일 0시부터
    enroll(lms, 1, kst(2026, 12, 18, 23, 59, 59))
    enroll(lms, 2, kst(2026, 12, 19))
    world.run("LMS_ENROLL", date(2026, 12, 22))
    assert ids(world) == [2]


def test_missed_days_widen_the_range(world, lms):
    world.run("LMS_ENROLL", date(2026, 12, 14))
    world.verdict["LMS_ENROLL"] = "BLOCKED"
    world.run("LMS_ENROLL", date(2026, 12, 15))         # 승인되지 않은 날은 기준이 되지 않는다
    enroll(lms, 1, kst(2026, 12, 12))
    enroll(lms, 2, kst(2026, 12, 11, 23, 59, 59))
    world.verdict.clear()
    world.run("LMS_ENROLL", date(2026, 12, 19))
    assert ids(world) == [1]


def test_recollecting_same_day_uses_same_range(world, lms):
    world.run("LMS_ENROLL", date(2026, 12, 21))
    world.run("LMS_ENROLL", date(2026, 12, 22))
    world.run("LMS_ENROLL", date(2026, 12, 22))
    first, second = [world.ops.get(c.run_id)["range_from"] for _, c in world.processed[1:]]
    assert first == second == kst(2026, 12, 19)


def test_values_and_time_zone(world, lms):
    lms.execute("insert into gaon.enrollment values (7, '2022010001', 3, '2026-09-01', 'C', 100, '2026-12-01 00:30:00.123456+00', '2026-12-01 01:00:00+00')")
    world.run("LMS_ENROLL", DAY)
    assert world.table("LMS_ENROLLMENT") == [{"_row_no": 1, "enrollment_id": "7", "student_no": "2022010001", "course_id": "3", "enrolled_on": "2026-09-01",
                                              "status": "C", "progress_pct": "100", "completed_at": "2026-12-01 09:30:00.123456+09:00",
                                              "updated_at": "2026-12-01 10:00:00+09:00"}]
    assert world.table("PROGRAM_PARTICIPATION") == []           # 행이 없어도 파일은 있다


# ── 전체 키 대조 ─────────────────────────────────────────

def test_sunday_key_check(world, lms):
    """증분 범위보다 오래된 행은 상태에 없거나 수정 시각이 다를 때만 다시 읽는다. 기준일 뒤의 행은 읽지 않는다"""
    world.run("LMS_ENROLL", date(2026, 12, 19))
    old, before = kst(2026, 12, 1), "2026-11-30 00:00:00+09:00"
    for key, moment in ((1, old), (2, old), (3, old), (4, kst(2026, 12, 18)), (5, kst(2026, 12, 21))):
        enroll(lms, key, moment)
    same = "2026-12-01 00:00:00+09:00"
    world.state = {"LMS_ENROLLMENT": {"1": same, "2": before, "4": before, "5": before, "9": same}}
    world.run("LMS_ENROLL", date(2026, 12, 20))
    assert ids(world) == [4, 2, 3] and [r["_row_no"] for r in world.table("LMS_ENROLLMENT")] == [1, 2, 3]
    assert [(r["enrollment_id"], r["updated_at"]) for r in world.table("LMS_ENROLLMENT_KEYS")][:2] == [("1", same), ("2", same)]
    assert len(world.table("LMS_ENROLLMENT_KEYS")) == 5 and world.table("PROGRAM_PARTICIPATION_KEYS") == []


@pytest.mark.parametrize("value", ("2026-12-01T00:00:00+09:00", "2026-12-01 00:00:00.000000+09:00", "2026-11-30 15:00:00+00:00", "2026-12-01 00:00:00"))
def test_same_time_in_other_notation(world, lms, value):
    """정제 단계가 시각을 다른 모양으로 적어도 같은 시각이면 다시 읽지 않는다"""
    world.run("LMS_ENROLL", date(2026, 12, 19))
    enroll(lms, 1, kst(2026, 12, 1))
    enroll(lms, 2, kst(2026, 12, 1))
    world.state = {"LMS_ENROLLMENT": {"1": value, "2": "2026-13-45"}}
    world.run("LMS_ENROLL", date(2026, 12, 20))
    assert ids(world) == [2]            # 읽을 수 없는 값은 다른 것으로 본다


def test_many_missed_rows(world, lms):
    world.run("LMS_ENROLL", date(2026, 12, 19))
    lms.execute("insert into gaon.enrollment select g, 's', 1, '2026-09-01', 'P', 0, null, '2026-12-01 00:00+09' from generate_series(1, 1201) g")
    world.run("LMS_ENROLL", date(2026, 12, 20))
    assert sorted(ids(world)) == list(range(1, 1202))


def test_key_check_schedule(world):
    """최초 실행은 모든 행을 읽으므로 대조하지 않는다. 일요일(20일)이 실패하면 다음 날 하고, 그 주에는 다시 하지 않는다"""
    def checked():
        return any(k.endswith("_KEYS.parquet") for k in world.storage.files if world.processed[-1][1].prefix in k)

    found = {}
    for day in (18, 19, 20, 21, 22, 27, 30):
        world.verdict = {"LMS_ENROLL": RuntimeError()} if day == 20 else {}
        world.run("LMS_ENROLL", date(2026, 12, day))
        found[day] = checked()
        if day != 20:                   # 키 목록 파일이 있을 때만 대조했다고 알린다
            assert world.processed[-1][1].key_check == world.last("LMS_ENROLL", date(2026, 12, day))["key_check"] == found[day]
    assert found == {18: False, 19: False, 20: True, 21: True, 22: False, 27: True, 30: False}


def test_missed_sunday_is_checked_later(world):
    world.run("LMS_ENROLL", date(2026, 12, 18))
    world.run("LMS_ENROLL", date(2026, 12, 22))         # 19~21일은 실행하지 않음
    assert any(k.endswith("_KEYS.parquet") for k in world.storage.files)


def test_snapshot_is_consistent(world, lms, pg):
    """증분을 읽은 뒤에 지워진 행도 키 목록에 있어야 한다. 조회마다 다른 시점을 보면 방금 읽은 행을 삭제로 판단한다"""
    world.run("LMS_ENROLL", date(2026, 12, 19))
    enroll(lms, 1, kst(2026, 12, 20, 10))
    db = world.runner.lms

    class Deleting(Postgres):
        def snapshot(self):
            @contextmanager
            def wrapped():
                with db.snapshot() as query:
                    def then_delete(sql, params=()):
                        rows = query(sql, params)
                        lms.execute("delete from gaon.enrollment")
                        return rows
                    yield then_delete
            return wrapped()

    world.runner.lms = Deleting(pg["reader"], "gaon")
    world.run("LMS_ENROLL", date(2026, 12, 20))
    assert ids(world) == [1] and len(world.table("LMS_ENROLLMENT_KEYS")) == 1


# ── 권한과 저장 ─────────────────────────────────────────

def test_col10_lms_reader_cannot_write(pg, lms):
    with psycopg.connect(**pg["reader"], autocommit=True) as con:
        for statement in ("insert into gaon.course values (1, 'x')", "update gaon.course set course_name = 'x'", "delete from gaon.course",
                          "truncate gaon.course", "create table gaon.t (a int)"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                con.execute(statement)


def test_every_table_has_stored_columns(world):
    """표마다 정해 둔 열이 그대로 저장된다"""
    put_employment(world, employment_csv(ROWS))
    world.runner.run_day(DAY)
    for source in ("HAKSA", "HAKSA_GRADE", "LMS", "LMS_ENROLL", "EMPLOYMENT"):
        run = world.last(source)
        names = {k.rsplit("/", 1)[1] for k in world.storage.files if f"run={run['run_id']}/" in k}
        assert {f"{t.name}.parquet" for t in SOURCES[source]} | {"manifest.json"} <= names
