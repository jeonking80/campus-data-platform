"""정제 결과를 실행 기록에 연결하는 부분 (VAL-50, 51, 55). 정제 작업은 정해 둔 건수를 돌려주는 대역을 쓴다."""
import os
import sys
import time
from contextlib import suppress
from datetime import date, timedelta

import psycopg
import pytest

from harness import employment_csv, put_employment
from pipeline import settings
from pipeline.gate import RefineFailed
from pipeline.process import GlueEngine, Processor
from pipeline.rules import ORDER
from test_files import ROWS

DAY, NEXT = date(2026, 12, 23), date(2026, 12, 24)


class FakeEngine:
    """수집한 행을 모두 유효로 센다. change로 표마다 건수를 바꾼다. meanwhile은 정제하는 동안 일어나는 일이다"""
    def __init__(self, world):
        self.world, self.requests, self.change, self.error, self.meanwhile = world, [], {}, None, lambda: None

    def __call__(self, requests):
        (q,), self.requests = requests, self.requests + requests
        self.meanwhile()
        if self.error:
            raise self.error
        tables = {}
        for t in ORDER[q["source"]]:
            n = self.world.saved[t]
            previous = self.world.ops.counts(q["previous"]["run_id"])[t] if q["previous"] else {"valid": 0, "quarantined": 0}
            collected = {"read": n, "loaded": n, "cause": 0, "derived": 0, "reread": 0}
            tables[t] = {**collected, "valid": n, "valid_rows": n, "quarantined": 0, "previous_valid": previous["valid"],
                         "previous_quarantined": previous["quarantined"], "new_valid": n, "new_quarantined": 0, "deleted_valid": previous["valid"],
                         "deleted_quarantined": previous["quarantined"], "valid_to_quarantined": 0, "quarantined_to_valid": 0, "warnings": 0, "quarantine_digest": "0", **self.change.get(t, {})}
            if t == "EMPLOYMENT":
                tables[t].setdefault("years", [{"survey_year": 2026, **{k: tables[t][k] for k in collected}}])
        return [{"run_id": q["run_id"], "tables": tables, "graduate_quarantined": 7}]


@pytest.fixture
def linked(world):
    """수집기의 process를 실제 연결 코드로 바꾼 환경"""
    engine = FakeEngine(world)
    processor = Processor(world.runner.univ, world.ops, engine, None)

    def process(source, collected):
        world.saved = {t: collected.files[f"{t}.parquet"]["rows"] for t in ORDER[source]}
        return processor(source, collected)

    world.runner.process, world.engine = process, engine
    put_employment(world, employment_csv(ROWS))
    return world


def test_request_names_the_exact_runs(linked):
    """정제 작업은 '마지막 결과'를 스스로 찾지 않고, 실행기가 정한 실행만 읽는다"""
    assert linked.runner.run_day(DAY)["EMPLOYMENT"] == "ACCEPTED"
    by_source = {q["source"]: q for q in linked.engine.requests}
    haksa = {"as_of": "2026-12-23", "run_id": linked.last("HAKSA")["run_id"]}
    assert by_source["HAKSA"]["parents"] == {} and by_source["HAKSA"]["previous"] is None
    assert by_source["EMPLOYMENT"]["parents"] == {"HAKSA": haksa} and set(by_source["LMS_ENROLL"]["parents"]) == {"HAKSA", "LMS"}
    saved = linked.ops.counts(linked.last("EMPLOYMENT")["run_id"])["EMPLOYMENT"]
    assert saved["read"] == saved["valid"] == len(ROWS) and linked.last("HAKSA")["graduate_quarantined"] == 7
    assert linked.last("EMPLOYMENT")["graduate_quarantined"] is None


def test_next_day_compares_with_the_accepted_run(linked):
    linked.runner.run_day(DAY)
    first = linked.last("EMPLOYMENT")["run_id"]
    linked.clock.time = linked.clock.time.replace(day=25)
    put_employment(linked, employment_csv(ROWS), as_of="2026-12-24")
    assert linked.runner.run_day(NEXT)["EMPLOYMENT"] == "ACCEPTED"
    request = [q for q in linked.engine.requests if q["source"] == "EMPLOYMENT"][-1]
    assert request["previous"] == {"as_of": "2026-12-23", "run_id": first}
    assert linked.last("EMPLOYMENT", NEXT)["previous_run_id"] == first


def block_course(world, lms):
    """기준 정보인 LMS 과정 1건이 격리되어 중단된 상태"""
    lms.execute("insert into gaon.course values (1, '온라인')")
    world.engine.change = {"LMS_COURSE": {"loaded": 0, "cause": 1, "valid": 0, "valid_rows": 0, "new_valid": 0, "quarantined": 1, "new_quarantined": 1}}
    results = world.runner.run_day(DAY)
    assert results["LMS"] == "BLOCKED" and results["LMS_ENROLL"] == "NOT_STARTED"
    return world.last("LMS")


def test_val50_block_and_approve(linked, lms):
    run = block_course(linked, lms)
    assert run["blocked_reason"] == "LMS_COURSE: 기준 정보 1건 격리"
    for by, reason in (("운영자", ""), ("운영자", "  "), ("", "확인함"), ("운영자", None)):
        with pytest.raises(ValueError, match="사유"):
            linked.ops.approve(run["run_id"], by, reason, linked.clock.now())
    linked.ops.approve(run["run_id"], "운영자", "폐지된 과정임을 확인함", linked.clock.now())
    approved = linked.last("LMS")
    assert (approved["status"], approved["approved_by"], approved["approved_reason"]) == ("ACCEPTED", "운영자", "폐지된 과정임을 확인함")
    linked.engine.change = {}
    assert linked.runner.run_day(DAY)["LMS_ENROLL"] == "ACCEPTED"       # 멈췄던 원천이 이어서 실행된다
    with pytest.raises(ValueError, match="중단된 실행만"):
        linked.ops.approve(run["run_id"], "운영자", "한 번 더", linked.clock.now())


def test_old_blocked_run_cannot_be_approved(linked, lms):
    """다시 수집한 뒤에 옛 결과를 승인하면 새 결과를 덮게 된다"""
    run = block_course(linked, lms)
    linked.engine.change = {}
    assert linked.runner.run_day(DAY, recollect=["LMS"])["LMS"] == "ACCEPTED"
    with pytest.raises(ValueError, match="더 나중에"):
        linked.ops.approve(run["run_id"], "운영자", "확인함", linked.clock.now())
    with linked.ops.lock(1, "LMS") as locked, pytest.raises(ValueError, match="수집하고 있어"):
        assert locked
        linked.ops.approve(run["run_id"], "운영자", "확인함", linked.clock.now())


def test_val51_mismatch_cannot_be_approved(linked, pg):
    linked.engine.change = {"EMPLOYMENT": {"loaded": len(ROWS) - 1}}
    assert linked.runner.run_day(DAY)["EMPLOYMENT"] == "FAILED"
    run = linked.last("EMPLOYMENT")
    assert (run["failure"], run["failure_detail"]) == ("MISMATCH", "EMPLOYMENT: 수집, 조사연도마다 대조가 맞지 않음") and linked.ops.counts(run["run_id"]) == {}
    with pytest.raises(ValueError, match="중단된 실행만"):
        linked.ops.approve(run["run_id"], "운영자", "확인함", linked.clock.now())
    # 코드를 거치지 않고 고쳐도 DB가 막는다
    good = linked.last("HAKSA")["run_id"]
    with psycopg.connect(**pg["ops"], autocommit=True) as con:
        for wrong in ("read = read + 1", "valid = valid + 1", "quarantined = 1"):
            with pytest.raises(psycopg.errors.CheckViolation):
                con.execute(f"update pipeline_table_count set {wrong} where run_id = %s", (good,))
        for wrong in ("approved_by = '운영자'", "blocked_reason = '기준 초과'", "blocked_reason = '기준 초과', approved_by = '운영자', approved_reason = ' ', approved_at = now()"):
            with pytest.raises(psycopg.errors.CheckViolation):
                con.execute(f"update pipeline_run set {wrong} where run_id = %s", (good,))


def test_val55_counts_by_survey_year(linked, pg):
    """조사연도별 건수를 저장한다. 연도를 알 수 없는 행도 한 행이다. 합계가 맞지 않으면 아무것도 남기지 않는다"""
    n = len(ROWS)
    empty = {"cause": 0, "derived": 0, "reread": 0}
    years = [{"survey_year": 2026, **empty, "read": n - 1, "loaded": n - 1}, {"survey_year": None, **empty, "read": 1, "loaded": 1}]
    linked.engine.change = {"EMPLOYMENT": {"years": years}}
    assert linked.runner.run_day(DAY)["EMPLOYMENT"] == "ACCEPTED"
    history = {r["source"]: r["years"] for r in linked.ops.history(1, DAY - timedelta(days=1), DAY)}
    run = linked.last("EMPLOYMENT")["run_id"]
    assert sorted(history.pop("EMPLOYMENT"), key=str) == sorted(({"run_id": run, **y} for y in years), key=str) and set(map(str, history.values())) == {"[]"}
    with psycopg.connect(**pg["ops"], autocommit=True) as con:      # 연도를 알 수 없는 행이 둘로 나뉘거나, 건수가 어긋난 채로 저장되지 않는다
        with pytest.raises(psycopg.errors.UniqueViolation):
            con.execute("insert into pipeline_year_count values (%s, null, 0, 0, 0, 0, 0)", (run,))
        with pytest.raises(psycopg.errors.CheckViolation):
            con.execute("update pipeline_year_count set loaded = loaded + 1 where run_id = %s", (run,))
    linked.engine.change = {"EMPLOYMENT": {"years": years[:1]}}
    assert linked.runner.run_day(DAY, recollect=["EMPLOYMENT"])["EMPLOYMENT"] == "FAILED"
    assert linked.last("EMPLOYMENT")["failure_detail"] == "EMPLOYMENT: 조사연도별 합계 대조가 맞지 않음"
    assert [r["years"] for r in linked.ops.history(1, DAY - timedelta(days=1), DAY)][-1] == []


def test_refine_failure_is_recorded(linked):
    linked.engine.error = RefineFailed("정제 작업이 실패함")
    assert linked.runner.run_day(DAY)["HAKSA"] == "FAILED"
    assert (linked.last("HAKSA")["failure"], linked.last("HAKSA")["failure_detail"]) == ("ERROR", "정제 작업이 실패함")


def test_manual_key_check(linked):
    """급하면 요일과 관계없이 전체 키 대조를 한다"""
    linked.runner.known = lambda source, day: {}
    linked.runner.run_day(DAY)                      # 수요일
    put_employment(linked, employment_csv(ROWS), as_of="2026-12-24")
    linked.clock.time = linked.clock.time.replace(day=25)
    linked.runner.run_day(NEXT, key_check=True)
    assert linked.last("LMS_ENROLL", NEXT)["key_check"] and linked.last("HAKSA_GRADE", NEXT)["key_check"] and not linked.last("LMS", NEXT)["key_check"]
    assert [q["key_check"] for q in linked.engine.requests if q["source"] == "LMS_ENROLL"] == [False, True]


@pytest.mark.parametrize("error", (None, ValueError))
def test_lock_is_free_as_soon_as_it_ends(linked, monkeypatch, error):
    """서버가 끊긴 접속을 늦게 정리해도 바로 다시 잠글 수 있다"""
    left = []
    with monkeypatch.context() as patch:
        patch.setattr(psycopg.Connection, "close", lambda con: left.append(con))        # 접속이 아직 남아 있는 상태
        with suppress(ValueError), linked.ops.lock(1, "LMS") as locked:
            assert locked
            if error:
                raise error
    with linked.ops.lock(1, "LMS") as again:
        assert left and again
    for con in left:
        con.close()


def drop_locks(pg):
    """잠금을 쥔 접속을 서버에서 끊는다. DB 재시작이나 유휴 접속 정리와 같은 상황이다"""
    with psycopg.connect(**pg["owner"], autocommit=True) as con:
        rows = con.execute("""select pg_terminate_backend(pid, 5000) from (select distinct pid from pg_locks where locktype = 'advisory'
                              and database = (select oid from pg_database where datname = current_database())) holders""").fetchall()
    assert rows and set(rows) == {(True,)}


def test_lost_lock_connection_keeps_the_result(linked, pg):
    """정제하는 몇 분 사이에 잠금 접속이 끊겨도, 끝난 실행의 결과와 다음 원천의 실행은 그대로다"""
    linked.engine.meanwhile = lambda: drop_locks(pg)
    assert linked.runner.run_day(DAY)["HAKSA"] == "ACCEPTED"
    assert linked.last("HAKSA")["status"] == linked.last("EMPLOYMENT")["status"] == "ACCEPTED"


def test_lost_lock_connection_keeps_the_error(linked, pg):
    with pytest.raises(ValueError, match="원래 오류"), linked.ops.lock(1, "LMS"):
        drop_locks(pg)
        raise ValueError("원래 오류")


def test_run_replaced_after_losing_its_lock_is_not_accepted(linked, pg):
    """잠금을 잃은 사이에 다른 실행이 시작되면, 먼저 하던 실행은 승인되지 않는다"""
    def replaced():
        drop_locks(pg)
        with linked.ops.lock(1, "HAKSA") as other:
            assert other
    linked.engine.meanwhile = replaced
    assert linked.runner.run_source("HAKSA", DAY) == "FAILED"
    assert linked.last("HAKSA")["failure"] == "INTERRUPTED"


def test_approved_by_someone_else_first(linked, lms, monkeypatch):
    """두 사람이 동시에 승인하면 늦은 쪽에 '이미 승인됐다'는 뜻으로 알린다"""
    run = block_course(linked, lms)
    read, stale = linked.ops.get, iter([run])
    linked.ops.approve(run["run_id"], "먼저", "확인함", linked.clock.now())
    monkeypatch.setattr(linked.ops, "get", lambda run_id: next(stale, None) or read(run_id))
    with pytest.raises(ValueError, match="중단된 실행만"):
        linked.ops.approve(run["run_id"], "나중", "확인함", linked.clock.now())
    assert linked.last("LMS")["approved_by"] == "먼저"


FAKE_DOCKER = """#!{python} -u
import json, os, signal, sys
box = os.environ["FAKE_DOCKER"]
if sys.argv[1] == "rm":
    os.kill(int(open(box + "/" + sys.argv[3]).read()), signal.SIGKILL)
    sys.exit()
open(box + "/" + sys.argv[sys.argv.index("--name") + 1], "w").write(str(os.getpid()))
print("Spark를 띄움")
for line in sys.stdin:
    n = json.loads(line)["n"]
    if n < 0:
        print("2022010001 오류")
        sys.exit(1)
    if n > 99:
        signal.pause()
    print("기록")
    print("RESULT " + json.dumps(dict(n=n, pid=os.getpid())))
"""


@pytest.fixture
def docker(monkeypatch, tmp_path):
    """docker 명령의 대역. 요청마다 답하고, 음수면 오류로 죽고, 100 이상이면 멈춘다"""
    (tmp_path / ".local").mkdir()
    (tmp_path / "bin").mkdir()
    program = tmp_path / "bin" / "docker"
    program.write_text(FAKE_DOCKER.replace("{python}", sys.executable), encoding="utf-8")
    program.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_DOCKER", str(tmp_path))
    monkeypatch.setattr(settings, "ROOT", tmp_path)
    return tmp_path / ".local"


def test_engine_keeps_one_job(docker):
    with GlueEngine() as engine:
        first, second = engine([{"n": 1}]), engine([{"n": 2}, {"n": 3}])
        (log,) = docker.iterdir()
        assert log.stat().st_mode & 0o777 == 0o600
    assert [r["n"] for r in first + second] == [1, 2, 3] and len({r["pid"] for r in first + second}) == 1
    assert list(docker.iterdir()) == []         # 잘 끝나면 기록을 남기지 않는다


@pytest.mark.parametrize("n", (-1, 100))
def test_engine_recovers_from_a_dead_job(docker, n):
    """작업이 죽거나 멈추면 실패로 끝내고, 다음 요청에서 새로 띄운다"""
    log = docker / "refine-error.log"
    log.write_text("지난 오류")
    log.chmod(0o644)
    with GlueEngine(limit=1) as engine:
        (before,) = engine([{"n": 1}])
        with pytest.raises(RefineFailed) as error:
            engine([{"n": n}])
        assert "2022010001" not in str(error.value) and log.stat().st_mode & 0o777 == 0o600
        assert ("2022010001" in log.read_text(encoding="utf-8")) == (n < 0) and "지난 오류" not in log.read_text(encoding="utf-8")
        assert engine([{"n": 5}])[0]["pid"] != before["pid"]


def test_engine_does_not_wait_after_an_error(docker):
    """요청을 처리하는 도중에 Ctrl-C로 끊거나 오류가 나면 작업이 끝나기를 기다리지 않는다"""
    begin = time.monotonic()
    with pytest.raises(KeyboardInterrupt), GlueEngine() as engine:
        engine([{"n": 1}])
        engine.job.stdin.write('{"n": 100}\n')
        engine.job.stdin.flush()
        raise KeyboardInterrupt
    assert time.monotonic() - begin < 10 and list(docker.iterdir()) == []


def test_engine_without_requests(docker):
    with GlueEngine(limit=1) as engine:
        assert engine([]) == [] and list(docker.iterdir()) == []


@pytest.mark.parametrize("moment", ("시작 전", "실행 중"))
def test_run_without_its_lock_does_not_start(linked, pg, monkeypatch, moment):
    """준비하는 사이에 잠금을 잃으면 시작하지 않는다. 다른 실행이 끝났든 아직 하고 있든 같다"""
    accepted, others = linked.ops.accepted, []

    def interrupted(*args, **kwargs):
        if "before" not in kwargs:          # 과거 기준일인지 확인한 뒤에 끼어든다
            return accepted(*args, **kwargs)
        monkeypatch.setattr(linked.ops, "accepted", accepted)
        drop_locks(pg)
        if moment == "시작 전":
            linked.clock.time = linked.clock.time.replace(day=25)
            others.append(linked.runner.run_source("HAKSA", NEXT))
        else:
            other = linked.ops.lock(1, "HAKSA")
            others.append(other)
            linked.ops.start(other.__enter__(), 1, "HAKSA", DAY, linked.clock.now(), None)
        return accepted(*args, **kwargs)
    monkeypatch.setattr(linked.ops, "accepted", interrupted)
    assert linked.runner.run_source("HAKSA", DAY) == "LOCKED"
    if moment == "시작 전":
        assert others == ["ACCEPTED"] and linked.last("HAKSA") is None
    else:
        assert linked.last("HAKSA")["status"] == "RUNNING"
        others[0].__exit__(None, None, None)


def test_interrupted_run_leaves_no_counts(linked, pg):
    def replaced():
        drop_locks(pg)
        with linked.ops.lock(1, "HAKSA"):
            pass
    linked.engine.meanwhile = replaced
    linked.runner.run_source("HAKSA", DAY)
    assert linked.ops.counts(linked.last("HAKSA")["run_id"]) == {}


def test_failure_after_the_end_is_an_error(linked):
    """INTERRUPTED가 아닌 이유로 이미 끝난 실행을 또 끝내려 하면 숨기지 않는다"""
    linked.runner.run_source("HAKSA", DAY)
    with pytest.raises(RuntimeError, match="이미 끝난"):
        linked.runner._fail(linked.last("HAKSA")["run_id"], "ERROR", "두 번째")
