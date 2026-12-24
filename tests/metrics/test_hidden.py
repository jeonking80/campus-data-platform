"""소수 집단 비공개의 시험. 모든 처리는 독립 검산과 비교하는 public을 거친다 (SUP-01~07)"""
import random
from datetime import date

import pytest

from campus import DAY, Campus, Values
from generator.truth import metric_check
from pipeline import metrics
from pipeline.gate import Mismatch
from test_metrics import BUSAN, JOB, SEOUL, crowd, random_campus

EMPLOYMENT = {"EMP_RATE", "EMP_INFO_RATE"}
LOCAL = {"LOCAL_EMP_COUNT", "LOCAL_SETTLE_RATE", "LOCAL_EMP_RATE", "OUTSIDE_EMP_RATE", "WEIGHTED_EMP_RATE"}
ENROLLED = {"PROGRAM_PART_RATE", "PROGRAM_COMPLETION_RATE", "INTERN_STUDENTS", "INTERN_COMPLETION_RATE", "INTERN_STUDENT_RATE", "INTERN_WEIGHTED_RATE"}


def public(c, as_of=DAY, **kwargs):
    rows = metrics.public(c.connect(as_of), c.univ, as_of, 0, **kwargs)
    return Values({(r["formula_version"], r["metric_code"], r["ref_year"], r["department_key"], r["segment"]): r for r in rows})


def hidden(values, year=2026, dept="*", segment="*"):
    return {k[1] for k, r in values.items() if k[2:] == (year, dept, segment) and r["status"] == "SUPPRESSED"}


def quota(c, **sizes):
    for d in c.rows["department"]:
        d["admission_quota"] = sizes[d["name"].replace("학과 ", "q")]


def graduates(c, dept, total, known, target, employed, intern=False):
    """졸업자, 확보 인원, 취업대상자, 취업자의 수를 맞춘다"""
    excluded, unknown = total - target, total - known
    for n, args in ((employed, (JOB, BUSAN)), (excluded, ("EXC_MILITARY",)), (unknown, ()), (total - employed - excluded - unknown, ("NOT_EMPLOYED",))):
        assert n >= 0
        for key in crowd(c, n, *args, dept=dept):
            if intern:
                c.intern(key, date(2025, 7, 1))


def enrolled(c, dept, total, joined=0, done=0):
    people = [c.student(dept) for _ in range(total)]
    for i, s in enumerate(people[:joined]):
        c.program(s, status="COMPLETED" if i < done else "DROPPED")
    return people


# ── 정의서의 예시 ──────────────────────────────────────────────

def test_example_of_three_departments():
    """다 3명은 규칙 1, 나 12명은 규칙 2로 숨긴다. 순서는 코드가 아니라 입학정원이다"""
    c = Campus(departments=("010", "020", "030"), industry=False)
    quota(c, q010=90, q020=30, q030=20)
    for dept, *n in (("030", 3, 3, 3, 2), ("020", 12, 12, 10, 9), ("010", 40, 40, 35, 20)):
        graduates(c, dept, *n)
    m = public(c)
    assert hidden(m, dept="030") == hidden(m, dept="020") == EMPLOYMENT and not hidden(m, dept="010") | hidden(m)
    assert m("EMP_RATE", dept="010") == (20, 35, 57.1) and m("EMP_RATE") == (31, 48, 64.6)
    row = m.row("EMP_RATE", dept="030")
    assert row["numerator"] is row["denominator"] is row["value"] is None and row["period_state"] == "PROVISIONAL"


@pytest.mark.parametrize("quotas, want", ((dict(q010=30, q020=20, q030=40), "020"), (dict(q010=20, q020=20, q030=40), "010"), (dict(q010=None, q020=90, q030=40), "020")))
def test_fixed_order(quotas, want):
    """정원이 작은 순, 같으면 코드순, 정원이 비어 있으면 맨 뒤"""
    c = Campus(departments=("010", "020", "030"), industry=False)
    quota(c, **quotas)
    for dept, n in (("010", 20), ("020", 20), ("030", 3)):
        graduates(c, dept, n, n, n, n if n < 5 else 10)
    m = public(c)
    assert [d for d in ("010", "020") if hidden(m, dept=d)] == [want]


def test_outside_two_hides_the_local_group():
    """취업대상자 80명, 지역 내 46명, 지역 외 2명, 소재지 미상 2명"""
    c = Campus()
    for n, *args in ((46, JOB, BUSAN), (2, JOB, SEOUL), (2, "EMP_FREELANCER"), (30, "NOT_EMPLOYED")):
        crowd(c, n, *args)
    c.target("LOCAL_EMP_COUNT", 50)
    m = public(c)
    assert hidden(m) == LOCAL and m("EMP_RATE") == (50, 80, 62.5) and m("SIDO_UNKNOWN_COUNT") == (2, None, 2)
    assert m.row("LOCAL_EMP_COUNT")["target_value"] == 50


def test_people_not_weights():
    """4명이 모두 12주 실습을 마치면 가중치 합은 6.0이지만 숨긴다. 현장실습 묶음도 4명이라 숨긴다"""
    c = Campus()
    people = enrolled(c, "010", 40, 20, 10)
    for s in people[:4]:
        c.intern(s, days=84)
    assert hidden(public(c)) == {"INTERN_STUDENTS", "INTERN_COMPLETION_RATE", "INTERN_STUDENT_RATE", "INTERN_WEIGHTED_RATE"}
    # 한 명이 여러 번 해도 학생 수로 센다
    for s in people[:4] * 3:
        c.intern(s, days=84)
    assert "INTERN_COMPLETION_RATE" in hidden(public(c))
    c.intern(people[4], days=84)
    assert not hidden(public(c))


@pytest.mark.parametrize("n, gone", ((0, False), (1, True), (4, True), (5, False)))
def test_one_to_four(n, gone):
    c = Campus(departments=("010", "020"), industry=False)
    for dept in ("010", "020"):
        for i in range(30):
            c.course(c.student(dept), status="COMPLETED" if i < (n if dept == "010" else 15) else "DROPPED")
    m = public(c)
    assert bool(hidden(m, dept="010")) == bool(hidden(m, dept="020")) == gone and not hidden(m)


@pytest.mark.parametrize("sizes, gone", (((4, 6, 20), 2), ((3, 5, 20), 3), ((3, 6, 20), 2), ((5, 5, 20), 0)))
def test_only_enrolments(sizes, gone):
    """아무도 이수하지 않아 수강 학생만 볼 수 있는 학과. 3명과 5명을 숨기면 합이 8명이라 기준 9명에 1명 모자라 하나를 더 숨긴다"""
    c = Campus(departments=("010", "020", "030"), industry=False)
    for dept, n in zip(("010", "020", "030"), sizes):
        for _ in range(n):
            c.course(c.student(dept), status="DROPPED")
    m = public(c)
    assert [bool(hidden(m, dept=d)) for d in ("010", "020", "030")] == [i < gone for i in range(3)] and not hidden(m)


def test_people_not_rows():
    """4명이 3건씩 하면 12건이지만 4명이다. 지난 학년도의 비교과는 재학생 항목이 없어 참여 학생으로만 알 수 있다"""
    c = Campus(departments=("010", "020"), industry=False)
    for dept, people in (("010", 4), ("020", 20)):
        for s in [c.student(dept) for _ in range(people)] * 3:
            c.course(s, status="DROPPED"), c.program(s, 2025, "DROPPED")
    m = public(c)
    assert "LMS_COMPLETION_RATE" in hidden(m, dept="010") and hidden(m, 2025, "010") == {"PROGRAM_COMPLETION_RATE"}


def test_past_year_has_no_roster():
    """지난 학년도에는 재학생 항목을 보지 않는다. 항목이 0명이라고 합계까지 숨기지 않는다"""
    c = Campus(departments=("010", "020", "030"), industry=False)
    for dept, joined, done in (("010", 20, 3), ("020", 20, 10), ("030", 20, 10)):
        for i in range(joined):
            c.program(c.student(dept), 2025, "COMPLETED" if i < done else "DROPPED")
    m = public(c)
    assert [("PROGRAM_COMPLETION_RATE" in hidden(m, 2025, d)) for d in ("010", "020", "030")] == [True, True, False]
    assert not hidden(m, 2025) and m("PROGRAM_COMPLETION_RATE", 2025) == (23, 60, 38.3)


# ── 전파 ──────────────────────────────────────────────────────

SPLIT = {"나눔 1": ((10, 9, 10, 4), (10, 9, 10, 4)), "나눔 2": ((12, 11, 12, 8), (8, 7, 8, 0))}


def crossed(departments, interns):
    """학과별 인원과 참여 여부별 인원이 주어진 값이 되도록 학과와 참여 여부를 엇갈려 나눈다"""
    c = Campus(departments=("010", "020"))
    kinds = {}
    for side, (split, names) in enumerate(((departments, ("010", "020")), (interns, (True, False)))):
        for name, (total, known, target, employed) in zip(names, split):
            assert target == total
            for kind, n in (("job", employed), ("unknown", total - known), ("none", known - employed)):
                kinds.setdefault(kind, ([], []))[side].extend([name] * n)
    for kind, (depts, sides) in kinds.items():
        assert len(depts) == len(sides)
        for dept, intern in zip(depts, sides):
            key = c.graduate(*{"job": (JOB, BUSAN), "unknown": (), "none": ("NOT_EMPLOYED",)}[kind], dept=dept)
            if intern:
                c.intern(key, date(2025, 7, 1))
    return c


@pytest.mark.parametrize("depts, sides", (("나눔 1", "나눔 2"), ("나눔 2", "나눔 1")), ids=("SUP-02", "SUP-03"))
def test_sup02_sup03_hidden_total_spreads(depts, sides):
    """한쪽 나눔에서 합계를 숨기면, 따로 보면 공개해도 되는 다른 쪽도 모두 숨긴다"""
    alone = {name: metric_check.suppress(dict(enumerate(cells))) for name, cells in SPLIT.items()}
    assert alone == {"나눔 1": ({0, 1}, True), "나눔 2": (set(), False)}
    m = public(crossed(SPLIT[depts], SPLIT[sides]))
    assert hidden(m) == EMPLOYMENT | LOCAL and all(hidden(m, dept=d) == EMPLOYMENT for d in ("010", "020"))
    assert all(hidden(m, segment=s) == {"EMP_RATE"} for s in ("INTERN", "NO_INTERN"))
    # 데이터 품질을 나타내는 건수는 합계를 숨길 때도 표시한다
    assert m("UNREGISTERED_COUNT") == (2, None, 2)


def test_sup04_program_total_hides_the_whole_family():
    """0명인 학과도 숨긴다. 기업 수는 인원이 아니므로 남는다"""
    c = Campus(departments=("010", "020", "050"))
    for s in enrolled(c, "010", 30, 20, 3)[:10] + enrolled(c, "020", 30, 6, 5)[:10]:
        c.intern(s)
    m = public(c)
    assert hidden(m) == ENROLLED and all(hidden(m, dept=d) == {"PROGRAM_PART_RATE", "PROGRAM_COMPLETION_RATE"} for d in ("010", "020", "050"))
    assert m("COMPANY_COUNT") == (1, None, 1)


@pytest.mark.parametrize("dept, gone", (("010", True), ("050", False)))
def test_sup05_hidden_department_is_a_target(dept, gone):
    """숨긴 학과 둘 중 하나라도 가중 이수학생 비율의 대상이면 숨긴다. 050과 060은 대상이 아니다"""
    c = Campus(departments=(dept, "060", "080"))
    quota(c, **{f"q{dept}": 10, "q060": 20, "q080": 30})
    enrolled(c, dept, 30, 20, 3), enrolled(c, "060", 30, 20, 10)
    for s in enrolled(c, "080", 30, 20, 10)[:9]:
        c.intern(s, days=84)
    m = public(c)
    assert hidden(m, dept=dept) and hidden(m, dept="060") and not hidden(m, dept="080")
    assert hidden(m) == ({"INTERN_WEIGHTED_RATE"} if gone else set())


def test_sup08_hidden_comes_before_not_computable():
    """취업대상자가 0명이라는 것도 숨긴다. 지난 학년도처럼 사람 수와 관계없는 '계산 불가'는 그대로 둔다"""
    c = Campus(departments=("010", "020"), industry=False)
    graduates(c, "010", 3, 3, 0, 0), graduates(c, "020", 30, 30, 20, 10)
    for i, s in enumerate(enrolled(c, "010", 30)):
        c.program(s, 2025, "COMPLETED" if i < 3 else "DROPPED")
    m = public(c)
    assert m("EMP_RATE", dept="010") == "SUPPRESSED" and c.metrics()("EMP_RATE", dept="010") == "NOT_COMPUTABLE"
    assert m("PROGRAM_COMPLETION_RATE", 2025) == "SUPPRESSED" and m("PROGRAM_PART_RATE", 2025) == m("PROGRAM_PART_RATE", 2025, "010") == "NOT_COMPUTABLE"


# ── 참조 계산, 검산과의 비교 ──────────────────────────────────────

def test_sup01_against_the_reference():
    """학과 5곳의 인원을 무작위로 정해, 숨긴 학과와 합계 숨김 여부가 참조 계산과 같은지 본다"""
    r, seen = random.Random(1), set()
    codes = ("010", "020", "030", "040", "070")
    for _ in range(60):
        c, cells = Campus(departments=codes, industry=False), {}
        for d in c.rows["department"]:
            total = r.choice((0, 3, 6, 9, 14, 30, 30, 40, 40))
            low = 2 if total >= 30 else 9       # 큰 학과는 모든 항목이 5명 이상이 되게 한다
            target = r.randint(total - total // low, total)
            employed = r.randint(target // 3 if low == 2 else 0, target)
            known = r.randint(total - target + employed, total)
            cells[d["department_key"]] = (total, known, target, employed)
            graduates(c, d["department_key"], *cells[d["department_key"]])
            d["admission_quota"] = r.choice((10, 20, 30))
        order = sorted(c.rows["department"], key=lambda d: (d["admission_quota"], d["department_key"]))
        want, total_hidden = metric_check.suppress({d["department_key"]: cells[d["department_key"]] for d in order})
        m = public(c)
        assert {d for d in codes if hidden(m, dept=d)} == (set(codes) if total_hidden else want), cells
        assert not total_hidden or hidden(m) == EMPLOYMENT | LOCAL
        seen.add((len(want), total_hidden))
    assert {(0, False), (2, False), (3, False)} <= seen and any(t for _, t in seen)


@pytest.mark.parametrize("block", range(4))
def test_sup01_random_campuses(block):
    """public은 숨길 목록이 검산과 다르면 Mismatch를 낸다"""
    states = {}
    for seed in range(block * 40, block * 40 + 40):
        c, as_of = random_campus(seed)
        # 반은 사람을 늘려, 다 숨기지 않고 일부만 숨기는 경우를 만든다
        if seed % 2:
            for i in range(60):
                key = c.graduate(JOB, c.home, None, c.rows["department"][i % len(c.rows["department"])]["department_key"], date(as_of.year - 1, 2, 1))
                c.course(key, date(as_of.year - 1, 5, 1))
                s = c.student(c.rows["department"][i % 2]["department_key"])
                c.program(s, metric_check.academic_year(as_of))
                c.intern(s, date(as_of.year - 1, 7, 1))
        try:
            for r in public(c, as_of).values():
                states.setdefault(r["metric_code"], set()).add(r["status"])
                assert r["status"] == "OK" or r["numerator"] is r["denominator"] is r["value"] is None
        except Mismatch as e:
            pytest.fail(f"seed {seed}, 기준일 {as_of}: {e}")
    assert {k for k, s in states.items() if "SUPPRESSED" not in s} == {"COMPANY_COUNT", "GRAD_QUARANTINED_COUNT", "UNREGISTERED_COUNT", "QUARANTINED_COUNT", "SIDO_UNKNOWN_COUNT"}
    assert all("OK" in s for s in states.values())


def test_a_wrong_list_is_caught(monkeypatch):
    c = Campus(departments=("010", "020", "030"), industry=False)
    graduates(c, "010", 3, 3, 3, 2), graduates(c, "020", 12, 12, 10, 9), graduates(c, "030", 40, 40, 35, 20)
    wrong = metrics.HIDDEN.replace("x.m <= s.stop", "x.m < s.stop")
    assert wrong != metrics.HIDDEN
    monkeypatch.setattr(metrics, "HIDDEN", wrong)
    with pytest.raises(Mismatch, match="숨길 지표 2개가 검산과 다릅니다.*EMP_RATE/2026/020"):
        public(c)


def test_sup06_nothing_is_printed(capfd, caplog):
    """숨기기 전의 값이 화면, 로그, 돌려준 행에 남지 않는다. 서비스 DB는 게시 작업에서 본다"""
    c = Campus(departments=("010", "020"), industry=False)
    graduates(c, "010", 4, 4, 4, 3), graduates(c, "020", 40, 40, 35, 20)
    with caplog.at_level(0):
        m = public(c)
    assert capfd.readouterr() == ("", "") and not caplog.records
    assert all(r["numerator"] is r["denominator"] is r["value"] is None for k, r in m.items() if r["status"] == "SUPPRESSED") and hidden(m, dept="010")


def test_versions_are_hidden_separately():
    """대상 학과가 다른 산식은 숨기는 지표도 다르다"""
    c = Campus(departments=("010", "050", "060"))
    quota(c, q010=30, q050=10, q060=20)
    enrolled(c, "050", 30, 20, 3), enrolled(c, "060", 30, 20, 10)
    for s in enrolled(c, "010", 30, 20, 10)[:9]:
        c.intern(s)
    old = metrics.formulas()[1]
    m = public(c, versions={1: old, 2: {**old, "internship_departments": {"2026": {"GAON": ["010", "050"]}}}})
    assert m("INTERN_WEIGHTED_RATE")[1] == 30 and m("INTERN_WEIGHTED_RATE", version=2) == "SUPPRESSED"
