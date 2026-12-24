"""저장된 원본으로 다시 정제하는 순서와 멈추는 조건 (RUN-03, RUN-08~11). 정제한 값은 tests/refine/test_days.py에서 확인한다"""
from datetime import date

import pytest

from harness import employment_csv, put_employment, put_industry, workbook
from pipeline.gate import RefineFailed
from pipeline.runner import DEPENDS, Runner
from test_files import ROWS
from test_process import drop_locks, linked  # noqa: F401

DAYS = [date(2026, 12, 21), date(2026, 12, 22), date(2026, 12, 23)]
ALL = {s: "ACCEPTED" for s in DEPENDS}
# 과정 1건이 매핑에 없어 격리된 결과. 기준 정보이므로 중단된다
UNMAPPED = {"LMS_COURSE": {"loaded": 0, "cause": 1, "valid": 0, "valid_rows": 0, "new_valid": 0, "quarantined": 1, "new_quarantined": 1}}


@pytest.fixture
def three(linked, lms):  # noqa: F811
    """사흘을 실행한 환경. 엑셀은 첫날에만 올라왔다. 이 뒤로 원천을 읽으면 오류가 난다"""
    lms.execute("insert into gaon.course values (1, '온라인'); insert into gaon.program values (1, '비교과', 2026)")
    put_industry(linked, workbook())
    for day in DAYS:
        linked.clock.time = linked.clock.time.replace(day=day.day + 1)
        put_employment(linked, employment_csv(ROWS), as_of=day.isoformat())
        assert linked.runner.run_day(day) == ALL
    linked.saved_files, linked.engine.requests = dict(linked.storage.files), []

    def forbidden(*args):
        raise AssertionError("재처리가 원천을 읽음")
    linked.runner._collect = linked.runner.known = forbidden
    return linked


def runs(world, day):
    return {s: world.last(s, day) for s in DEPENDS}


def test_run03_past_day_cannot_be_recollected(three):
    three.runner._collect = Runner._collect.__get__(three.runner)
    with pytest.raises(ValueError, match="재처리하세요"):
        three.runner.run_day(DAYS[0], recollect=["HAKSA"])


def test_run08_following_days_are_done_in_order(three):
    """지정한 날부터 마지막 날까지, 새로 만든 앞날의 결과를 이어받는다. 원본은 처음 수집한 것을 쓴다"""
    before = {d: runs(three, d) for d in DAYS}
    assert three.runner.reprocess(DAYS[1]) == {DAYS[1]: ALL, DAYS[2]: ALL}
    assert three.storage.files == three.saved_files and runs(three, DAYS[0]) == before[DAYS[0]]
    second, third = runs(three, DAYS[1]), runs(three, DAYS[2])
    for s in DEPENDS:
        assert second[s]["run_id"] != before[DAYS[1]][s]["run_id"] and second[s]["raw_run_id"] == (before[DAYS[0]] if s == "INDUSTRY" else before[DAYS[1]])[s]["run_id"]
        assert second[s]["previous_run_id"] == before[DAYS[0]][s]["run_id"] and third[s]["previous_run_id"] == second[s]["run_id"]
        assert all(second[s][k] == before[DAYS[1]][s][k] for k in ("range_from", "key_check", "file_sha256", "file_received_at", "collected_at"))
    requests = three.engine.requests
    assert [(q["as_of"], q["source"]) for q in requests] == [(d.isoformat(), s) for d in DAYS[1:] for s in DEPENDS]
    enroll = requests[3]
    assert enroll["raw"]["run_id"] == before[DAYS[1]]["LMS_ENROLL"]["run_id"] and enroll["parents"]["HAKSA"]["run_id"] == second["HAKSA"]["run_id"]
    # 다시 처리한 것을 또 처리해도 맨 처음 수집한 원본을 쓴다
    three.runner.reprocess(DAYS[2])
    assert three.last("HAKSA", DAYS[2])["raw_run_id"] == before[DAYS[2]]["HAKSA"]["run_id"] and three.runner.unfinished() is None


def test_run09_stopped_reprocess_blocks_the_next_day(three):
    """둘째 날 도중에 실패하면 멈추고, 끝내기 전에는 다음 날을 수집하지 않는다"""
    engine, count = three.engine, iter(range(100))

    def fail_later():
        if next(count) == 7:            # 첫날 6개, 둘째 날의 두 번째 원천인 성적
            raise RefineFailed("정제 작업이 실패함")
    engine.meanwhile = fail_later
    results = three.runner.reprocess(DAYS[0])
    assert list(results) == DAYS[:2] and results[DAYS[0]] == ALL and results[DAYS[1]] == {**ALL, "HAKSA_GRADE": "FAILED"}
    assert three.runner.unfinished() == DAYS[1]
    three.clock.time = three.clock.time.replace(day=25)
    with pytest.raises(ValueError, match="2026-12-22부터 재처리"):
        three.runner.run_day(date(2026, 12, 24))
    engine.meanwhile = lambda: None
    assert three.runner.reprocess(DAYS[1]) == {d: ALL for d in DAYS[1:]} and three.runner.unfinished() is None


def test_stop_in_the_middle_of_a_day_restarts_from_that_day(three):
    """첫날의 학사만 새로 만들고 멈추면, 그날의 뒤 원천도 옛 결과이므로 그날부터 다시 해야 한다"""
    three.runner._again("HAKSA", DAYS[0], three.last("HAKSA", DAYS[0]))
    assert three.runner.unfinished() == DAYS[0]


def test_run10_new_reason_stops_and_approval_continues(three):
    three.engine.change = UNMAPPED
    results = three.runner.reprocess(DAYS[0])
    assert results == {DAYS[0]: {**ALL, "LMS": "BLOCKED", "LMS_ENROLL": "NOT_STARTED"}}
    three.ops.approve(three.last("LMS", DAYS[0])["run_id"], "운영자", "폐지된 과정", three.clock.now())
    # 승인한 것과 사유와 건수가 같으면 다시 묻지 않는다. 뒤의 날짜는 새 사유가 없는지 따로 본다
    results = three.runner.reprocess(DAYS[0])
    assert results[DAYS[0]] == ALL and results[DAYS[1]]["LMS"] == "BLOCKED"
    kept = three.last("LMS", DAYS[0])
    assert (kept["status"], kept["approved_by"], kept["approved_reason"]) == ("ACCEPTED", "운영자", "폐지된 과정")
    # 승인했던 날이라도 새 사유가 더해지면 다시 멈춘다
    three.engine.change = {**UNMAPPED, "PROGRAM": UNMAPPED["LMS_COURSE"]}
    assert three.runner.reprocess(DAYS[0])[DAYS[0]]["LMS"] == "BLOCKED" and three.last("LMS", DAYS[0])["approved_by"] is None


def test_run11_blocked_day_is_accepted_after_a_fix(linked, lms):  # noqa: F811
    """매핑이 틀려 중단된 날을 고친 뒤 다시 정제하면 승인된다. 그날 시작하지 못한 원천은 '미수집'으로 남는다"""
    lms.execute("insert into gaon.course values (1, '온라인')")
    linked.engine.change = UNMAPPED
    assert linked.runner.run_day(DAYS[2])["LMS"] == "BLOCKED"
    linked.engine.change = {}
    results = linked.runner.reprocess(DAYS[2])[DAYS[2]]
    assert results["LMS"] == "ACCEPTED" and results["LMS_ENROLL"] == results["INDUSTRY"] == "NOT_COLLECTED"
    assert linked.runner.run_day(DAYS[2])["LMS_ENROLL"] == "ACCEPTED"


def test_blocked_recollection_is_not_hidden(three):
    """마지막 날에 다시 수집했다가 중단된 결과가, 재처리한 뒤 앞서 승인된 결과에 가려지지 않는다"""
    three.runner._collect = Runner._collect.__get__(three.runner)
    three.engine.change = UNMAPPED
    assert three.runner.run_day(DAYS[2], recollect=["LMS"])["LMS"] == "BLOCKED"
    blocked = three.last("LMS", DAYS[2])
    assert three.runner.reprocess(DAYS[2])[DAYS[2]]["LMS"] == "BLOCKED"
    assert three.last("LMS", DAYS[2])["raw_run_id"] == blocked["run_id"]


def test_unknown_day(three):
    with pytest.raises(ValueError, match="저장된 원본이 없습니다"):
        three.runner.reprocess(date(2026, 12, 1))


# ── 마지막 기준일에서 멈춘 재처리 (RUN-12) ───────────────────────────

THU = date(2026, 12, 24)


def next_day(world):
    """원천을 다시 읽을 수 있게 하고 다음 날로 간다"""
    world.runner._collect = Runner._collect.__get__(world.runner)
    world.clock.time = world.clock.time.replace(day=25)
    put_employment(world, employment_csv(ROWS), as_of=THU.isoformat())


def test_run12_stop_on_the_last_day_blocks_the_next_day(three):
    """뒤에 이어받은 날짜가 없어도, 학사만 새 결과이고 성적은 옛 결과이면 끝난 것이 아니다"""
    count = iter(range(100))

    def fail_grade():
        if next(count) == 1:
            raise RefineFailed("정제 작업이 실패함")
    three.engine.meanwhile = fail_grade
    assert three.runner.reprocess(DAYS[2])[DAYS[2]] == {**ALL, "HAKSA_GRADE": "FAILED"}
    assert three.runner.unfinished() == DAYS[2]
    next_day(three)
    with pytest.raises(ValueError, match="2026-12-23부터 재처리"):
        three.runner.run_day(THU)
    assert three.runner.reprocess(DAYS[2]) == {DAYS[2]: ALL} and three.runner.unfinished() is None
    assert three.runner.run_day(THU) == ALL


def test_run12_approval_alone_does_not_finish_the_last_day(three):
    three.engine.change = UNMAPPED
    assert three.runner.reprocess(DAYS[2])[DAYS[2]] == {**ALL, "LMS": "BLOCKED", "LMS_ENROLL": "NOT_STARTED"}
    three.ops.approve(three.last("LMS", DAYS[2])["run_id"], "운영자", "폐지된 과정", three.clock.now())
    assert three.runner.unfinished() == DAYS[2]
    assert three.runner.reprocess(DAYS[2]) == {DAYS[2]: ALL} and three.runner.unfinished() is None


def test_run12_last_day_can_also_be_recollected(three):
    """원본을 다시 쓸 수 없을 때를 위해, 멈춘 날이 마지막 기준일이면 그날을 다시 수집해 끝낼 수도 있다"""
    three.runner._again("HAKSA", DAYS[2], three.last("HAKSA", DAYS[2]))
    assert three.runner.unfinished() == DAYS[2]
    three.runner._collect = Runner._collect.__get__(three.runner)
    assert three.runner.run_day(DAYS[2]) == ALL and three.runner.unfinished() is None


def test_failed_recollection_does_not_block_the_next_day(three):
    """재처리가 아니라 재수집 뒤에 다음 원천이 실패한 것은 평소의 실패다. 다음 날의 수집을 막지 않는다"""
    next_day(three)
    three.clock.time = three.clock.time.replace(day=24)
    count = iter(range(100))

    def fail_grade():
        if next(count) == 1:
            raise RefineFailed("정제 작업이 실패함")
    three.engine.meanwhile = fail_grade
    put_employment(three, employment_csv(ROWS), as_of=DAYS[2].isoformat())
    assert three.runner.run_day(DAYS[2], recollect=["HAKSA"])["HAKSA_GRADE"] == "FAILED"
    three.engine.meanwhile = lambda: None
    next_day(three)
    assert three.runner.run_day(THU) == ALL


# ── 수집과 재처리를 함께 실행 (RUN-13) ─────────────────────────────

def test_run13_reprocess_cannot_start_during_a_day(three):
    next_day(three)
    seen = []

    def other():
        three.engine.meanwhile = lambda: None
        with pytest.raises(ValueError, match="실행 중"):
            three.runner.reprocess(DAYS[0])
        seen.append(three.ops.last(three.runner.univ.id, "HAKSA", DAYS[0])["raw_run_id"])
    three.engine.meanwhile = other
    assert three.runner.run_day(THU) == ALL and seen == [None] and three.runner.unfinished() is None


def test_run13_nothing_starts_during_a_reprocess(three):
    next_day(three)
    seen = []

    def other():
        three.engine.meanwhile = lambda: None
        with pytest.raises(ValueError, match="재처리하고 있"):
            three.runner.run_day(THU)
        with pytest.raises(ValueError, match="실행 중"):
            three.runner.reprocess(DAYS[0])
        seen.append(three.runner.run_source("LMS", THU))
    three.engine.meanwhile = other
    assert three.runner.reprocess(DAYS[0]) == {d: ALL for d in DAYS} and seen == ["LOCKED"] and three.runner.unfinished() is None
    assert three.runner.run_day(THU) == ALL


def test_run13_day_stops_when_a_reprocess_slipped_in(three, pg):
    """하루치를 실행하다 잠금 접속이 끊긴 사이 재처리가 지나가다 멈췄으면, 남은 원천을 옛 상태 위에 쌓지 않는다"""
    next_day(three)
    count = iter(range(100))

    def other():
        n = next(count)
        if n == 4:                  # 하루치의 다섯 번째 원천인 취업
            drop_locks(pg)
            three.runner.reprocess(DAYS[0])
        if n == 6:                  # 재처리의 두 번째 원천인 성적
            raise RefineFailed("정제 작업이 실패함")
    three.engine.meanwhile = other
    with pytest.raises(ValueError, match="2026-12-21부터 재처리"):
        three.runner.run_day(THU)
    assert three.last("INDUSTRY", THU) is None and three.last("EMPLOYMENT", THU)["failure"] == "INTERRUPTED"


# ── 오늘 승인한 엑셀 (COL-22) ────────────────────────────────

@pytest.mark.parametrize("trouble", ("깨진 파일", "빈 폴더", "그대로"))
def test_col22_todays_file_is_not_replaced_by_yesterdays(three, trouble):
    """오늘 새 엑셀을 승인한 뒤 다시 실행해도 어제 파일로 돌아가지 않는다"""
    three.runner._collect = Runner._collect.__get__(three.runner)
    put_industry(three, workbook(lambda b: b["활동"].append(["C-0001", date(2026, 4, 1), "기술자문", None])))
    assert three.runner.run_day(DAYS[2])["INDUSTRY"] == "ACCEPTED"
    today = three.ops.accepted(three.runner.univ.id, "INDUSTRY")
    assert today["raw_run_id"] is None
    if trouble == "깨진 파일":
        put_industry(three, b"broken")
        assert three.runner.run_day(DAYS[2], recollect=["INDUSTRY"])["INDUSTRY"] == "FAILED"
    else:
        if trouble == "빈 폴더":
            (three.inbox / three.runner.univ.code / "industry" / "industry.xlsx").unlink()
        three.engine.requests = []
        assert three.runner.run_day(DAYS[2], recollect=["HAKSA"])["INDUSTRY"] == "ACCEPTED"
        assert [q["source"] for q in three.engine.requests].count("INDUSTRY") == 1
    now = three.ops.accepted(three.runner.univ.id, "INDUSTRY")
    assert now["file_sha256"] == today["file_sha256"] and now["seq"] > today["seq"] and now["previous_run_id"] == today["previous_run_id"]


# ── 승인을 이어받는 조건 (RUN-10) ─────────────────────────────

@pytest.mark.parametrize("change", ("다른 행", "졸업자 수"))
def test_same_reason_for_other_rows_needs_a_new_approval(three, lms, change):
    """중단 사유의 문구와 건수가 같아도 격리된 행이나 졸업자 수가 다르면 다시 묻는다"""
    three.engine.change = UNMAPPED
    three.runner.reprocess(DAYS[2])
    approved = three.last("LMS", DAYS[2])["run_id"]
    three.ops.approve(approved, "운영자", "폐지된 과정", three.clock.now())
    if change == "다른 행":
        three.engine.change = {"LMS_COURSE": {**UNMAPPED["LMS_COURSE"], "quarantine_digest": "1"}}
    else:
        lms.execute("update pipeline_run set graduate_quarantined = 3 where run_id = %s", (approved,))
    assert three.runner.reprocess(DAYS[2])[DAYS[2]]["LMS"] == "BLOCKED"
