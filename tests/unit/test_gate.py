"""대조와 중단 기준의 경계 (VAL-40~49, 51, 53~55). 건수만으로 판단한다"""
import pytest

from pipeline import rules
from pipeline.gate import LIMITS, YEAR_COUNTS, Mismatch, blocked, reconcile
from pipeline.sources import SOURCES


def counts(fresh, cause, derived=0, reread=0, before=0, valid=None, **values):
    loaded = fresh - cause - derived
    valid = loaded if valid is None else valid
    collected = {"read": fresh + reread, "loaded": loaded, "cause": cause, "derived": derived, "reread": reread}
    return {**collected, "years": [{"survey_year": 2026, **collected}], "valid": valid, "valid_rows": valid,
            "quarantined": cause + derived, "previous_valid": before, "previous_quarantined": 0, "new_valid": valid, "new_quarantined": cause + derived,
            "deleted_valid": before, "deleted_quarantined": 0, "valid_to_quarantined": 0, "quarantined_to_valid": 0, "warnings": 0, **values}


@pytest.mark.parametrize("case, table, given, stops", (
    ("VAL-40 5.0%", "EMPLOYMENT", counts(200, 10), False),
    ("VAL-41 5.5%", "EMPLOYMENT", counts(200, 11), True),
    ("VAL-42 9건", "EMPLOYMENT", counts(100, 9), False),
    ("10건 10%", "EMPLOYMENT", counts(100, 10), True),
    ("VAL-43", "EMPLOYMENT", counts(1000, 10, 500), False),
    ("VAL-44", "GRADE", counts(800, 50, reread=1200), True),
    ("성적 49건", "GRADE", counts(100, 49), False),
    ("VAL-45 학과 1건", "DEPT", counts(8, 1), True),
    ("기준 정보의 파생 격리", "PROFESSOR", counts(100, 0, 1), True),
    ("VAL-52", "EMPLOYMENT", counts(100, 9, 5), False),
    ("VAL-54 분모 0", "GRADE", counts(0, 0, reread=300, before=5000, valid=5000), False),
    ("기업 4건", "COMPANY", counts(60, 4), False), ("기업 5건", "COMPANY", counts(60, 5), True), ("기업 5.0%", "COMPANY", counts(100, 5), False),
    ("0건", "EMPLOYMENT", counts(0, 0), False)))
def test_quarantine_limit(case, table, given, stops):
    assert bool(blocked(table, given, first=True)) is stops


@pytest.mark.parametrize("case, table, before, after, stops", (
    ("VAL-46 20%", "EMPLOYMENT", 1000, 800, False), ("VAL-47", "EMPLOYMENT", 1000, 799, True),
    ("VAL-48 49건", "EMPLOYMENT", 200, 151, False), ("VAL-53 50건", "EMPLOYMENT", 200, 150, True),
    ("성적 499건", "GRADE", 1000, 501, False), ("성적 500건", "GRADE", 1000, 500, True),
    ("기업 20%", "COMPANY", 60, 48, False), ("기업 13건", "COMPANY", 60, 47, True), ("기업 9건", "COMPANY", 40, 31, False), ("기업 10건", "COMPANY", 40, 30, True),
    ("실습 19건", "INTERNSHIP", 90, 71, False), ("실습 20건", "INTERNSHIP", 90, 70, True),
    ("학과 2건", "DEPT", 8, 6, False), ("학과 3건", "DEPT", 8, 5, True), ("늘어남", "EMPLOYMENT", 100, 900, False), ("모두 사라짐", "EMPLOYMENT", 720, 0, True)))
def test_drop_limit(case, table, before, after, stops):
    given = counts(after, 0, before=before)
    assert bool(blocked(table, given, first=False)) is stops


def test_val49_first_run_has_no_drop_check():
    assert blocked("EMPLOYMENT", counts(0, 0, before=1000), first=True) == []


PREVIOUS = {"valid": 100, "quarantined": 0}


@pytest.mark.parametrize("change, name", (
    ({"read": 201}, "원본 행 수"), ({"loaded": 199}, "수집"), ({"new_valid": 199}, "유효 상태"), ({"new_quarantined": 0}, "격리 상태"),
    ({"previous_valid": 99, "deleted_valid": 99}, "어제 상태"), ({"valid_rows": 191}, "유효 행과 키")))
def test_val51_mismatch(change, name):
    good = counts(200, 10, before=100)
    reconcile("EMPLOYMENT", good, 200, PREVIOUS)
    with pytest.raises(Mismatch, match=name):
        reconcile("EMPLOYMENT", {**good, **change}, 200, PREVIOUS)


@pytest.mark.parametrize("name", YEAR_COUNTS)
def test_val55_years_do_not_add_up(name):
    """조사연도별 건수의 합이 전체와 다르면 어느 해의 행을 잃어버렸거나 두 번 센 것이다"""
    good = counts(200, 10, 5, reread=3, before=100)
    (all_years,) = good["years"]
    unknown = {"survey_year": None, "read": 4, "loaded": 1, "cause": 1, "derived": 1, "reread": 1}
    parts = [unknown, {**all_years, **{n: all_years[n] - unknown[n] for n in YEAR_COUNTS}}]
    reconcile("EMPLOYMENT", {**good, "years": parts}, 203, PREVIOUS)
    parts[1][name] -= 1
    with pytest.raises(Mismatch, match="조사연도별 합계"):
        reconcile("EMPLOYMENT", {**good, "years": parts}, 203, PREVIOUS)
    reconcile("GRADE", {**good, "years": parts}, 203, PREVIOUS)        # 취업 등록만 연도별로 센다


@pytest.mark.parametrize("change", ({"read": 5, "loaded": 1}, {"survey_year": 2026}))
def test_val55_errors_that_cancel_out(change):
    """합계는 맞지만 한 해의 건수가 어긋나거나 같은 해가 두 번 있다"""
    good = counts(200, 10)
    (all_years,) = good["years"]
    odd = {"survey_year": 2025, **dict.fromkeys(YEAR_COUNTS, 0), **change}
    with pytest.raises(Mismatch, match="조사연도마다"):
        reconcile("EMPLOYMENT", {**good, "years": [odd, {**all_years, **{n: all_years[n] - odd[n] for n in YEAR_COUNTS}}]}, 200, None)


def test_every_table_has_rules_and_limits():
    """수집기의 표 정의, 검사 규칙, 중단 기준이 같은 표와 열을 가리킨다"""
    assert set(LIMITS) == set(rules.RULES)
    for source, tables in SOURCES.items():
        assert set(rules.ORDER[source]) == {t.name for t in tables}
        for t in tables:
            rule = rules.RULES[t.name]
            assert (tuple(c.source for c in rule.columns), rule.keys, rule.modified) == (t.columns, t.keys, t.modified)


@pytest.mark.parametrize("univ", ("GAON", "NURI"))
def test_mappings_match_the_design(univ):
    """매핑 설정이 설계서 4장의 표와 같다"""
    import spec_check as spec
    found, second = rules.load(univ)["codes"], univ == "NURI"
    assert found["status"] == spec.codes(univ, "학적 상태") and found["outcome"] == spec.codes(univ, "졸업 후 상태")
    activity = spec.activity_codes()
    assert found["activity"] == {c[second]: name for name, c in activity.items()} and found["internship"] == {c[2 + second]: name for name, c in activity.items()}
    assert rules.load(univ)["sido"] == spec.LOCAL[univ]
