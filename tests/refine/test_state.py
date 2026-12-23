"""상태 이어받기와 대조 (STA-01~06, 09, 10, 12, 14), 건수를 세는 방법 (VAL-43, 44, 52, 54), 행 순서 (RUN-05)"""
import random
import shutil
from datetime import date, timedelta

import pyarrow.parquet as pq
import pytest

from lab import Lab, grade, haksa, job, student
from pipeline.gate import Mismatch, blocked, reconcile

MON = date(2026, 12, 21)
DAYS = [MON + timedelta(days=i) for i in range(4)]
NO, LATE, BROKEN = "2022010001", "2022010002", "2022010003"
STATE = ("valid", "quarantined", "new_valid", "new_quarantined", "deleted_valid", "deleted_quarantined", "valid_to_quarantined", "quarantined_to_valid")


@pytest.fixture(scope="module")
def base(spark, tmp_path_factory):
    lab = Lab(spark, tmp_path_factory.mktemp("lake"))
    lab.run("HAKSA", day=DAYS[0], **haksa([student(NO), student(BROKEN)]))
    return lab


def check(result, saved, previous=None):
    for table, c in result.counts.items():
        reconcile(table, c, saved, previous and previous.counts[table])
    return next(iter(result.counts.values()))


def keys(*numbers):
    return {"GRADE": [(str(n), "2026-12-01 10:00:00") for n in numbers]}


@pytest.fixture(scope="module")
def example(base):
    """시험 목록 5장의 손계산 예시"""
    lab = base.branch("HAKSA")
    lab.first = lab.run("HAKSA_GRADE", day=DAYS[0], GRADE=[grade(i, NO) for i in range(1, 101)] + [grade(i, NO, SCORE="120") for i in (101, 102)])
    return lab


def test_sta01_state_reconciliation(example):
    assert check(example.first, 102)["valid"] == 100
    new = {"UPD_DT": "2026-12-22 10:00:00"}
    rows = [grade(i, NO, **new) for i in range(201, 206)] + [grade(206, NO, SCORE="120", **new)] + [grade(i, NO, SCORE="130", **new) for i in (4, 5)] + [grade(101, NO, SCORE="99", **new)]
    result = example.branch("HAKSA", "HAKSA_GRADE").run("HAKSA_GRADE", day=DAYS[1], GRADE=rows, key_check=True, keys=keys(*range(4, 102), *range(201, 207)))
    c = check(result, 9, example.first)
    assert tuple(c[n] for n in STATE) == (101, 3, 5, 1, 3, 1, 2, 1)
    # STA-05: 오류로 바뀐 행은 어제 값으로 남지 않는다
    assert {r["grade_id"] for r in result.valid("GRADE")} == {*range(6, 102), *range(201, 206)}


def test_sta12_lost_row_is_found(example):
    """상태에서 행을 하나 지우면 원천에서 삭제된 증거가 없으므로 대조가 실패한다"""
    lab = example.branch("HAKSA", "HAKSA_GRADE")
    ref = lab.runs["HAKSA_GRADE"][0]
    folder = lab.root / "lake-pii/state/GRADE/univ=GAON" / f"as_of={ref['as_of']}" / f"run={ref['run_id']}"
    backup = lab.root / "backup"
    shutil.copytree(folder, backup)
    try:
        (file,) = folder.glob("*.parquet")
        table = pq.read_table(file)
        file.unlink()
        for crc in folder.glob(".*.crc"):
            crc.unlink()
        pq.write_table(table.filter([i != "50" for i in table["GRADE_ID"].to_pylist()]), file)
        result = lab.run("HAKSA_GRADE", day=DAYS[1], GRADE=[])
        with pytest.raises(Mismatch, match="유효 상태"):
            check(result, 0, example.first)
    finally:
        shutil.rmtree(folder)
        shutil.move(backup, folder)


@pytest.fixture(scope="module")
def timeline(base):
    """사흘 동안 한 번에 확인한다. 성적 번호마다 다른 사례다"""
    lab = base.branch("HAKSA")
    stays, wrong = grade(1, NO), grade(2, NO, SCORE="120")
    lab.days = [lab.run("HAKSA_GRADE", day=DAYS[0], GRADE=[stays, wrong, grade(3, NO), grade(4, LATE), grade(5, NO), grade(6, NO, SCORE="120"), grade(7, BROKEN), grade(8, NO)])]
    # 둘째 날: 늦은 학생이 등록되고, 다른 학생은 졸업일이 지워진다
    lab.run("HAKSA", day=DAYS[1], **haksa([student(NO), student(LATE), student(BROKEN, GRAD_DT=None)]))
    lab.days.append(lab.run("HAKSA_GRADE", day=DAYS[1], GRADE=[stays, wrong, grade(3, NO, SCORE="91", UPD_DT="2026-12-22 09:00:00")]))
    # 셋째 날: 전체 키 대조. 5와 6은 삭제됐고, 8은 자정 뒤에 수정됐으며, 9는 자정 뒤에 새로 입력됐다
    after = ("2026-12-24 01:00:00",)
    listed = {"GRADE": [(str(n), "2026-12-01 10:00:00") for n in (1, 2, 3, 4, 7)] + [("8", *after), ("9", *after)]
              + [("1.0", "2026-12-01 10:00:00")]}      # 표기만 다른 같은 키가 있어도 한 번만 센다
    lab.days.append(lab.run("HAKSA_GRADE", day=DAYS[2], GRADE=[stays, wrong], key_check=True, keys=listed))
    return lab


def test_timeline_counts(timeline):
    first, second, third = timeline.days
    check(first, 8)
    check(second, 3, first)
    check(third, 2, second)


def test_sta02_changed_value(timeline):
    rows = [{r["grade_id"]: str(r["raw_score"]) for r in d.valid("GRADE")} for d in timeline.days]
    assert [r[3] for r in rows] == ["87.50", "91.00", "91.00"]
    assert timeline.days[1].counts["GRADE"]["new_valid"] == 0


def test_sta03_sta04_reread(timeline):
    """바뀌지 않은 행은 다시 읽은 중복으로만 세고, 고치지 않은 오류는 첫날에만 새 격리다"""
    counts = [d.counts["GRADE"] for d in timeline.days]
    assert [c["reread"] for c in counts] == [0, 2, 2] and [c["loaded"] for c in counts] == [5, 1, 0]
    assert [c["cause"] for c in counts] == [3, 0, 0]
    assert ["RANGE_INVALID" == d.reasons("GRADE").get(2) for d in timeline.days] == [True] * 3


def test_sta06_student_arrives_later(timeline):
    first, second, _ = timeline.days
    assert next(r["reason_code"] for r in first.bad("GRADE") if r["row_no"] == 4) == "STUDENT_NOT_FOUND"
    assert second.counts["GRADE"]["quarantined_to_valid"] == 1 and 4 in {r["grade_id"] for r in second.valid("GRADE")}


def test_parent_is_quarantined_later(timeline):
    """성적은 그대로인데 학생이 격리되면 이어받은 성적도 파생 격리된다. 오늘 읽은 행이 아니므로 수집 건수에는 넣지 않는다"""
    second = timeline.days[1]
    row = next(r for r in second.bad("GRADE") if r["source_record_id"] == "7")
    assert (row["reason_code"], row["origin"], row["is_derived"]) == ("PARENT_QUARANTINED", "CARRIED", True)
    assert second.counts["GRADE"]["valid_to_quarantined"] == 1 and second.counts["GRADE"]["derived"] == 0


def test_sta09_sta10_sta14_deletion(timeline):
    second, third = timeline.days[1:]
    assert 5 in {r["grade_id"] for r in second.valid("GRADE")}              # 전체 키 대조 전까지는 남아 있다
    c = third.counts["GRADE"]
    assert (c["deleted_valid"], c["deleted_quarantined"]) == (1, 1)
    assert {r["grade_id"] for r in third.valid("GRADE")} == {1, 3, 4, 8}    # 8은 어제 값을 유지하고 9는 읽지 않는다


def test_val44_val54_reread_rows_leave_the_denominator(base):
    lab, rows = base.branch("HAKSA"), [grade(i, NO) for i in range(1, 1201)]
    first = lab.run("HAKSA_GRADE", day=DAYS[0], GRADE=rows)
    same = lab.branch("HAKSA", "HAKSA_GRADE").run("HAKSA_GRADE", day=DAYS[1], GRADE=rows[:300])
    c = check(same, 300, first)
    assert c["reread"] == 300 and blocked("GRADE", c, first=False) == []
    new = [grade(i, NO, SCORE="120" if i > 1950 else "80") for i in range(1201, 2001)]
    c = check(lab.run("HAKSA_GRADE", day=DAYS[1], GRADE=rows + new), 2000, first)
    assert (c["read"], c["reread"], c["cause"]) == (2000, 1200, 50) and blocked("GRADE", c, first=False) == ["GRADE: 800건 중 50건 격리"]


def test_val43_val52_derived_rows_do_not_block(spark, tmp_path):
    """파생 격리는 비율에도 건수에도 넣지 않는다"""
    lab, numbers = Lab(spark, tmp_path), [f"2022{i:06}" for i in range(1, 1001)]
    lab.run("HAKSA", **haksa([student(n, **({"GRAD_DT": None} if i < 500 else {})) for i, n in enumerate(numbers)]))
    rows = [job(i, n, **({"outcome_code": "Z99"} if i >= 990 else {})) for i, n in enumerate(numbers)]
    c = check(lab.branch("HAKSA").run("EMPLOYMENT", EMPLOYMENT=rows), 1000)
    assert (c["cause"], c["derived"]) == (10, 500) and blocked("EMPLOYMENT", c, first=True) == []
    c = check(lab.branch("HAKSA").run("EMPLOYMENT", EMPLOYMENT=rows[495:586] + rows[991:]), 100)
    assert (c["cause"], c["derived"]) == (9, 5) and blocked("EMPLOYMENT", c, first=True) == []


def test_run05_row_order_does_not_matter(base):
    """입력 순서를 섞어도 남는 행과 사유가 같다"""
    rows = [job(5, NO), job(3, NO), job(4, NO, updated_at="2026-06-01T10:00:00+09:00"), job(9, NO, updated_at="2026-05-01T10:00:00+09:00"),
            job(20, BROKEN), job(21, BROKEN, work_sido="서울"), job(30, NO, survey_year="2025", outcome_code="Z99"), job(31, NO, survey_year="2025")]
    results = []
    for seed in (None, 1, 2):
        shuffled = list(rows)
        if seed:
            random.Random(seed).shuffle(shuffled)
        r = base.branch("HAKSA").run("EMPLOYMENT", EMPLOYMENT=shuffled)
        results.append(({str(sorted(v.items())) for v in r.valid("EMPLOYMENT")}, sorted((b["source_record_id"], b["reason_code"]) for b in r.bad("EMPLOYMENT")), r.counts))
    assert results[0] == results[1] == results[2]
    assert "('record_id', 3)" in results[0][0].pop()        # 수정 시각이 같으면 번호가 가장 작은 행
