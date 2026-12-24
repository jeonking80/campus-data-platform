"""집계 SQL의 시험. 모든 계산은 독립 검산과 비교하는 raw를 거친다 (MET-02, 04~08, 20~29)"""
import random
from datetime import date, timedelta
from decimal import Decimal

import duckdb
import pytest

from campus import DAY, FEBRUARY, Campus, raw
from generator.reference import UNIVERSITIES
from pipeline import metrics
from pipeline.gate import Mismatch
from pipeline.runner import DEPENDS

BUSAN, SEOUL, JOB = "KR-26", "KR-11", "EMP_HEALTH_INS"
UNKNOWN = "NOT_COMPUTABLE"


def crowd(campus, n, *args, **kwargs):
    return [campus.graduate(*args, **kwargs) for _ in range(n)]


@pytest.fixture
def hundred():
    """지표 정의서 3장의 예시: 부산 소재 대학의 졸업자 100명"""
    c = Campus()
    for n, *args in ((30, JOB, BUSAN), (14, JOB, SEOUL), (2, "EMP_OVERSEAS"), (4, "EMP_FREELANCER"), (8, "EXC_FURTHER_STUDY"), (3, "EXC_MILITARY"), (20, "NOT_EMPLOYED"),
                     (8,), (2, "QUARANTINED")):
        crowd(c, n, *args)
    crowd(c, 4, JOB, BUSAN, foreign=True)
    crowd(c, 5, foreign=True)
    return c


# ── 정의서의 예시 (MET-02) ─────────────────────────────────────

def test_example_of_100_graduates(hundred):
    m = hundred.metrics(quarantined=7)
    assert m("EMP_RATE") == (50, 80, 62.5) and m("EMP_INFO_RATE") == (90, 100, 90.0) and m("LOCAL_EMP_COUNT") == (30, None, 30)
    assert m("LOCAL_SETTLE_RATE") == (30, 50, 60.0) and m("LOCAL_EMP_RATE") == (30, 80, 37.5) and m("OUTSIDE_EMP_RATE") == (16, 80, 20.0)
    assert m("WEIGHTED_EMP_RATE") == (25.8, 80, 32.3)
    assert [m(c)[0] for c in ("UNREGISTERED_COUNT", "QUARANTINED_COUNT", "SIDO_UNKNOWN_COUNT")] == [8, 2, 4] and m("GRAD_QUARANTINED_COUNT", 0) == (7, None, 7)
    assert m("EMP_RATE", dept="010") == (50, 80, 62.5) and m("EMP_RATE", dept="050") == UNKNOWN and m.row("EMP_RATE", dept="050")["department_name"] == "학과 050"


def test_values_are_exact_decimals(hundred):
    """실수로 저장하면 25.8이 25.800000000000001이 된다"""
    rows = hundred.metrics().values()
    assert {type(r[n]) for r in rows for n in ("numerator", "value")} == {Decimal, int, type(None)}
    counts = {r["metric_code"]: str(r["value"]) for r in rows if r["denominator"] is None and r["status"] == "OK"}
    assert len(counts) == 7 and counts["LOCAL_EMP_COUNT"] == "30" and not [v for v in counts.values() if "." in v]


def test_everyone_employed_locally_is_70_percent_when_weighted():
    c = Campus()
    crowd(c, 10, JOB, BUSAN)
    m = c.metrics()
    assert m("EMP_RATE")[2] == 100.0 and m("WEIGHTED_EMP_RATE")[2] == 70.0


@pytest.mark.parametrize("done, total, want", ((1, 16, 6.3), (9, 16, 56.3), (209, 400, 52.3), (0, 7, 0.0), (7, 7, 100.0)))
def test_rounding(done, total, want):
    c = Campus()
    s = c.student()
    for i in range(total):
        c.course(s, status="COMPLETED" if i < done else "DROPPED")
    assert c.metrics()("LMS_COMPLETION_RATE") == (done, total, want)


def test_rounding_of_weights():
    """지역 외 1명 ÷ 200명은 0.15%이다. 실수로 계산하면 0.1%가 된다"""
    c = Campus()
    crowd(c, 1, JOB, SEOUL)
    crowd(c, 199, "NOT_EMPLOYED")
    assert c.metrics()("WEIGHTED_EMP_RATE") == (0.3, 200, 0.2)


def test_example_of_internship_weights():
    """한 학생이 5주, 약 9주, 약 15주를 수료하면 1.5만 인정한다"""
    c = Campus()
    s = c.student()
    for start, end in ((date(2026, 3, 2), date(2026, 4, 5)), (date(2026, 7, 1), date(2026, 8, 31)), (date(2026, 9, 1), date(2026, 12, 18))):
        c.intern(s, start, (end - start).days + 1)
    m = c.metrics()
    assert m("INTERN_WEIGHTED_RATE") == (1.5, 1, 150.0) and m("INTERN_STUDENTS") == (1, None, 1) and m("INTERN_STUDENT_RATE") == (1, 1, 100.0)


@pytest.mark.parametrize("days, weight", ((27, 0), (28, 0.5), (55, 0.5), (56, 1.0), (83, 1.0), (84, 1.5)))
def test_weight_boundaries(days, weight):
    c = Campus()
    c.intern(c.student(), date(2026, 3, 2), days)
    assert c.metrics()("INTERN_WEIGHTED_RATE") == (weight, 1, weight * 100)


def test_targets():
    """목표는 대학 전체 지표에만 붙고, 산식 버전이 다르면 값을 붙이지 않는다"""
    c = Campus()
    c.company()
    c.target("COMPANY_COUNT", 80, base=0)
    c.target("EMP_RATE", 70, version=2)
    c.target("LOCAL_EMP_RATE", 50, year=2025)
    m = c.metrics()

    def goal(*args, **kwargs):
        return tuple(m.row(*args, **kwargs)[n] for n in ("target_state", "target_value", "base_year", "base_value"))
    assert goal("COMPANY_COUNT") == ("SET", 80, 2023, 0) and goal("EMP_RATE") == ("VERSION_MISMATCH", None, None, None)
    assert goal("LOCAL_EMP_RATE") == goal("EMP_RATE", dept="010") == goal("EMP_RATE", segment="INTERN") == ("NONE", None, None, None)


# ── 연도와 기준일 ─────────────────────────────────────────────

def test_met04_a_wrong_query_is_caught(hundred, monkeypatch):
    """미상을 분모에서 빼도록 SQL을 바꾸면 검산이 잡아낸다. 문구에는 인원이 없다"""
    wrong = metrics.FACTS.replace("substr(outcome_code, 1, 4) <> 'EXC_'", "substr(outcome_code, 1, 4) not in ('EXC_', 'UNKN')")
    assert wrong != metrics.FACTS
    monkeypatch.setattr(metrics, "FACTS", wrong)
    with pytest.raises(Mismatch, match="EMP_RATE/2026") as e:
        hundred.metrics()
    assert not {"50", "70", "80", "100"} & set(str(e.value).replace("/", " ").replace(",", " ").split())


def test_met05_past_years_of_enrolled_rates():
    c = Campus()
    s = c.student()
    c.program(s, 2025)
    c.intern(s, date(2025, 7, 1))
    m = c.metrics()
    for code in ("PROGRAM_PART_RATE", "INTERN_STUDENT_RATE", "INTERN_WEIGHTED_RATE"):
        assert m(code, 2025) == UNKNOWN and m(code, 2026) == (0, 1, 0.0), code
    assert m("PROGRAM_PART_RATE", 2025, "010") == UNKNOWN and m("PROGRAM_COMPLETION_RATE", 2025) == (1, 1, 100.0) and m("INTERN_COMPLETION_RATE", 2025) == (1, 1, 100.0)


def test_met06_rows_after_the_day_are_not_counted():
    c = Campus()
    s, firm = c.student(), c.company()
    for day in (DAY, DAY + timedelta(days=1)):
        c.course(s, day, "DROPPED")
        c.intern(s, day, status="IN_PROGRESS", company=firm)
    c.activity(c.company(), DAY)
    c.activity(c.company(), DAY + timedelta(days=1))
    m = c.metrics()
    assert m("LMS_COMPLETION_RATE") == (0, 1, 0.0) and m("INTERN_COMPLETION_RATE") == (0, 1, 0.0) and m("COMPANY_COUNT") == (2, None, 2)


@pytest.mark.parametrize("day, want", ((date(2026, 12, 31), "PROVISIONAL"), (date(2027, 1, 1), "FINAL")))
def test_met07_period_state(hundred, day, want):
    hundred.graduate(JOB, day=date(2025, 2, 20))
    m = hundred.metrics(day)
    assert m.row("EMP_RATE")["period_state"] == m.row("UNREGISTERED_COUNT")["period_state"] == want
    assert m.row("EMP_RATE", 2025)["period_state"] == "FINAL" and m.row("LMS_COMPLETION_RATE")["period_state"] == "IN_PROGRESS"
    assert m.row("GRAD_QUARANTINED_COUNT", 0)["period_state"] is None


def test_met08_new_version_is_added(hundred):
    old = metrics.formulas()[1]
    before, m = hundred.metrics(), hundred.metrics(versions={1: old, 2: {**old, "weighted_employment": {"local": 10, "outside": 0}}})
    assert {k: r for k, r in m.items() if k[0] == 1} == before and len(m) == 2 * len(before)
    assert m("WEIGHTED_EMP_RATE") == (25.8, 80, 32.3) and m("WEIGHTED_EMP_RATE", version=2) == (30, 80, 37.5)


def test_years():
    """졸업 기간이 끝나지 않은 2027년은 계산하지 않는다. 자료가 없는 연도는 행이 없고 진행 중인 학년도는 항상 있다"""
    c = Campus()
    c.graduate(day=date(2026, 8, 21))
    c.graduate(day=date(2023, 8, 21))
    c.course(c.student(), date(2024, 2, 29))
    m = c.metrics()
    assert {k[2] for k in m if k[1] == "EMP_RATE"} == {2024, 2026} and {k[2] for k in m if k[1] == "LMS_COMPLETION_RATE"} == {2023, 2026}
    assert m("EMP_RATE") == UNKNOWN and m("LMS_COMPLETION_RATE") == UNKNOWN and m("INTERN_COMPLETION_RATE") == UNKNOWN and m("COMPANY_COUNT") == (0, None, 0)
    # 2월의 진행 중인 학년도는 전년도이다
    assert {k[2] for k in c.metrics(date(2027, 2, 28)) if k[1] == "COMPANY_COUNT"} == {2026} and ("EMP_RATE", 2027) in {k[1:3] for k in c.metrics(date(2027, 3, 1))}


def test_without_industry():
    """산학협력 파일이 한 번도 승인되지 않았으면 0이 아니라 행이 없다"""
    c = Campus(industry=False)
    c.graduate(JOB, BUSAN)
    m = c.metrics()
    codes = {k[1] for k in m}
    assert not {x for x in codes if x.startswith(("INTERN", "COMPANY"))} and {k[4] for k in m} == {"*"} and m("EMP_RATE") == (1, 1, 100.0)
    assert {r["target_state"] for r in m.values()} == {"NONE"}


def test_internship_of_a_missing_student():
    """산학협력만 어제 결과를 쓰는 날, 오늘 명단에 없는 학생의 실습은 세지 않는다"""
    c = Campus()
    c.intern("없는 학생", date(2024, 7, 1))
    c.intern("없는 학생", date(2026, 7, 1))
    m = c.metrics()
    assert m("COMPANY_COUNT")[0] == m("INTERN_STUDENTS")[0] == 0 and m("INTERN_COMPLETION_RATE") == UNKNOWN and {k[2] for k in m if k[1] == "COMPANY_COUNT"} == {2026}


def test_target_departments_exist():
    """설정의 학과 코드가 틀리면 대상 학생이 조용히 줄어든다"""
    left = {"GAON": {"050", "060"}, "NURI": {"D04", "D05"}}
    for formula in metrics.formulas().values():
        for departments in formula["internship_departments"].values():
            assert {u: {d.code for d in UNIVERSITIES[u].depts} - set(codes) for u, codes in departments.items()} == left
            assert all(set(codes) <= {d.code for d in UNIVERSITIES[u].depts} for u, codes in departments.items())


def test_year_without_target_departments():
    c = Campus()
    c.intern(c.student(), date(2027, 3, 2), 28)
    m = c.metrics(date(2027, 4, 1))
    assert m("INTERN_WEIGHTED_RATE", 2027) == UNKNOWN and m("INTERN_STUDENT_RATE", 2027) == (1, 1, 100.0)


# ── 분자와 분모를 바꾸는 사례 ──────────────────────────────────

def test_met20_met21():
    base = [(JOB, BUSAN), ("NOT_EMPLOYED", None), ("NOT_EMPLOYED", None)]

    def rates(*people):
        c = Campus()
        for outcome, sido in people:
            c.graduate(outcome, sido)
        m = c.metrics()
        return m("EMP_RATE")[:2], m("EMP_INFO_RATE")[:2]
    assert rates(*base) == ((1, 3), (3, 3))
    assert rates(*base[:2], ("EXC_FURTHER_STUDY", None)) == ((1, 2), (3, 3))
    assert rates(*base[:2], (None, None)) == ((1, 3), (2, 3))


def test_met22_met23_area():
    c = Campus()
    c.graduate(JOB, BUSAN)                  # 본사가 어디든 정제한 근무지는 사업장 기준이다
    c.graduate("EMP_OVERSEAS", BUSAN)
    m = c.metrics()
    assert m("LOCAL_EMP_COUNT")[0] == 1 and m("LOCAL_SETTLE_RATE")[:2] == (1, 2) and m("LOCAL_EMP_RATE")[:2] == (1, 2)
    assert m("OUTSIDE_EMP_RATE")[:2] == (1, 2) and m("WEIGHTED_EMP_RATE")[:2] == (1.0, 2)


def test_met24_progress_is_not_completion():
    c = Campus()
    c.course(c.student(), status="IN_PROGRESS", progress=100)
    assert c.metrics()("LMS_COMPLETION_RATE") == (0, 1, 0.0)


def test_met25_summer_graduate():
    c = Campus()
    c.student()
    c.program(c.graduate(day=date(2026, 8, 21)))
    m = c.metrics()
    assert m("PROGRAM_PART_RATE") == (0, 1, 0.0) and m("PROGRAM_COMPLETION_RATE") == (1, 1, 100.0)


def test_met26_agreement_period():
    c = Campus()
    for start, end, day in ((date(2026, 5, 1), date(2026, 6, 30), date(2026, 6, 30)), (date(2026, 5, 1), date(2026, 6, 30), date(2026, 7, 1)),
                            (date(2026, 5, 1), None, date(2026, 5, 1)), (date(2026, 5, 1), None, date(2026, 4, 30))):
        c.activity(c.company(start, end), day)
    assert c.metrics()("COMPANY_COUNT")[0] == 2


def test_met27_two_internships():
    c = Campus()
    s = c.student()
    c.intern(s)
    c.intern(s, date(2026, 9, 1), status="DROPPED")
    m = c.metrics()
    assert m("INTERN_STUDENTS")[0] == 1 and m("INTERN_COMPLETION_RATE") == (1, 2, 50.0) and m("INTERN_STUDENT_RATE") == (1, 1, 100.0)


def test_met28_weighted_target():
    """표준이 아닌 실습과 대상이 아닌 학과(간호 050). 050의 재학생은 분모에도 없다"""
    c = Campus()
    c.intern(c.student(), standard=False)
    c.intern(c.student("050"))
    assert c.metrics()("INTERN_WEIGHTED_RATE") == (0, 1, 0.0)


def test_met29_segments():
    """졸업 전에 시작했다가 중도 포기한 졸업자는 참여, 졸업한 뒤에 시작한 졸업자는 미참여"""
    c = Campus()
    c.intern(c.graduate(JOB, BUSAN), date(2025, 7, 1), status="DROPPED")
    c.intern(c.graduate("NOT_EMPLOYED"), FEBRUARY)
    c.intern(c.graduate("NOT_EMPLOYED"), FEBRUARY + timedelta(days=1), status="IN_PROGRESS")
    c.graduate(JOB, SEOUL)
    m = c.metrics()
    assert m("EMP_RATE", segment="INTERN") == (1, 2, 50.0) and m("EMP_RATE", segment="NO_INTERN") == (1, 2, 50.0) and m("EMP_RATE") == (2, 4, 50.0)
    assert {k[1] for k in m if k[4] != "*"} == {"EMP_RATE"}


# ── 두 구현의 대조 ─────────────────────────────────────────────

def random_campus(seed):
    """경계의 날짜와 드문 상태가 자주 나오는 작은 대학"""
    r = random.Random(seed)
    c = Campus(*r.choice((("GAON", ("010", "050", "080")), ("NURI", ("D01", "D04")))), industry=r.random() < 0.9)
    as_of = r.choice((DAY, date(2026, 12, 31), date(2027, 1, 1), date(2027, 2, 28), date(2027, 3, 1), date(2026, 3, 1), date(2024, 2, 29)))
    depts = [d["department_key"] for d in c.rows["department"]]

    def day():
        edge = r.choice((as_of, date(2025, 3, 1), date(2026, 3, 1), date(2026, 2, 28), date(2024, 2, 29), date(2026, 12, 31), date(2025, 12, 31), date(2027, 3, 1)))
        return edge + timedelta(days=r.choice((-200, -1, 0, 1, 90)))
    outcomes = (None, "QUARANTINED", "UNKNOWN", "NOT_EMPLOYED", JOB, JOB, "EMP_OVERSEAS", "EMP_FREELANCER", "EXC_FURTHER_STUDY", "EXC_FOREIGN", "EXC_APPROVED")
    people = [c.student(r.choice(depts), r.choice(("ENROLLED", "ENROLLED", "ENROLLED", "ON_LEAVE", "COMPLETED", "WITHDRAWN"))) for _ in range(r.randrange(12))]
    for _ in range(r.randrange(20)):
        foreign, outcome = r.random() < 0.15, r.choice(outcomes)
        # 내국인의 외국인 코드는 정제 단계에서 격리된다
        outcome = "QUARANTINED" if outcome == "EXC_FOREIGN" and not foreign else outcome
        people.append(c.graduate(outcome, r.choice((None, c.home, SEOUL)), r.choice((None, day())), r.choice(depts), day(), foreign))
    firms = [c.company(day(), None) for _ in range(3)]
    c.rows["company"][0]["agreement_to"] = c.rows["company"][0]["agreement_from"] + timedelta(days=r.choice((0, 1, 200)))
    states = ("COMPLETED", "COMPLETED", "IN_PROGRESS", "DROPPED")
    for _ in range(r.randrange(25) if people else 0):
        s = r.choice(people)
        c.course(s, day(), r.choice(states))
        c.program(s, r.randint(2023, 2027), r.choice(states))
        c.intern(s, day(), r.choice((1, 27, 28, 55, 56, 83, 84, 120)), r.choice(states), r.random() < 0.8, r.choice(firms))
        c.activity(r.choice(firms), day())
    return c, as_of


@pytest.mark.parametrize("block", range(4))
def test_met03_random_campuses(block):
    """raw는 집계와 검산이 다르면 Mismatch를 낸다. 전체 데이터는 tests/local에서 비교한다"""
    states = set()
    for seed in range(block * 40, block * 40 + 40):
        c, as_of = random_campus(seed)
        try:
            states |= {(r["metric_code"], r["status"]) for r in c.metrics(as_of).values() if r["status"] == UNKNOWN or r["value"]}
        except Mismatch as e:
            pytest.fail(f"seed {seed}, 기준일 {as_of}: {e}")
    rates = {c for c, _ in states if c.endswith("RATE")}
    assert len(rates) == 12 and all({(c, "OK"), (c, UNKNOWN)} <= states for c in rates)


def test_compare_finds_extra_missing_and_repeated_rows(hundred):
    con = hundred.connect()
    rows, checked = raw(con, "GAON", DAY, 0), metrics.audit(metrics._rows(con), "GAON", BUSAN, DAY, metrics.formulas()[1])
    checked[metrics.QUARANTINED_GRADUATES] = ("OK", 0, None, 0)
    metrics._compare(rows, checked)
    key = ("LOCAL_EMP_COUNT", 2026, "*", "*")
    one = next(r for r in rows if r["metric_code"] == key[0])
    for wrong_rows, wrong_checked in ((rows, {k: v for k, v in checked.items() if k != key}), ([r for r in rows if r is not one], checked),
                                      ([{**r, "value": 31} if r is one else r for r in rows], checked)):
        with pytest.raises(Mismatch, match="지표 1개가 검산과 다릅니다.*LOCAL_EMP_COUNT/2026"):
            metrics._compare(wrong_rows, wrong_checked)
    with pytest.raises(Mismatch, match="둘 이상"):
        metrics._compare([*rows, one], checked)
    # 빠진 행 하나와 겹친 행 하나가 서로 가려 주지 않는다
    quarantined = next(r for r in rows if r["metric_code"] == "GRAD_QUARANTINED_COUNT")
    with pytest.raises(Mismatch, match="둘 이상"):
        metrics._compare([{**one, "value": 99}, *(r for r in rows if r is not quarantined)], checked)
    for wrong in ({"value": 999}, {"ref_year": 2026}):
        with pytest.raises(Mismatch, match="GRAD_QUARANTINED_COUNT"):
            metrics._compare([{**r, **wrong} if r is quarantined else r for r in rows], checked)


def test_quarantine_mark_on_a_valid_registration_is_caught():
    """유효한 등록이 있는 졸업자를 정제가 '미상(격리)'으로 잘못 적으면 검산이 드러낸다"""
    c = Campus()
    crowd(c, 5, JOB, BUSAN)
    con = c.connect()
    con.execute("update graduate_outcome set outcome_code = 'UNKNOWN_QUARANTINED', work_sido_code = null")
    with pytest.raises(Mismatch, match="EMP_RATE/2026"):
        raw(con, "GAON", DAY, 0)


def test_formula_without_departments_and_no_formula():
    c = Campus()
    c.intern(c.student())
    m = c.metrics(versions={1: {k: v for k, v in metrics.formulas()[1].items() if k != "internship_departments"}})
    assert m("INTERN_WEIGHTED_RATE") == UNKNOWN and m("INTERN_STUDENT_RATE") == (1, 1, 100.0) and not c.metrics(versions={})


def test_load_reads_only_the_given_run(tmp_path, hundred):
    """실행기가 정해 준 실행의 파일만 읽는다"""
    con = hundred.connect()
    for run in ("r1", "r2"):
        for table in metrics.TABLES:
            folder = tmp_path / table / "univ=GAON" / f"as_of={DAY}" / f"run={run}"
            folder.mkdir(parents=True)
            con.execute(f"copy (from {table} {'limit 0' if run == 'r2' else ''}) to '{folder}/part-0.parquet'")
    con = duckdb.connect()
    runs = {s: {"as_of": DAY.isoformat(), "run_id": "r1"} for s in DEPENDS}
    metrics.load(con, f"{tmp_path}/", "GAON", runs)
    full = raw(con, "GAON", DAY, 0)
    assert next(r for r in full if r["metric_code"] == "EMP_RATE" and r["department_key"] == r["segment"] == "*")["denominator"] == 80
    metrics.load(con, f"{tmp_path}/", "GAON", {s: r for s, r in runs.items() if s != "INDUSTRY"})
    assert not [r for r in raw(con, "GAON", DAY, 0) if r["metric_code"] == "COMPANY_COUNT"]


def test_dollar_in_a_comment_is_not_a_parameter():
    assert not [s for s in (metrics.FACTS, metrics.METRICS, metrics.HIDDEN) if "--" in s] and "$이름" in (metrics.HERE / "facts.sql").read_text(encoding="utf-8")


def test_tables_are_read_once_for_all_formulas(hundred, monkeypatch):
    seen, read, one = [], metrics._rows, metrics.formulas()[1]
    monkeypatch.setattr(metrics, "_rows", lambda con: seen.append(1) or read(con))
    assert {r["formula_version"] for r in metrics.public(hundred.connect(), "GAON", DAY, 0, {1: one, 2: one})} == {1, 2} and seen == [1]
