"""값의 형식과 코드. 원천마다 한 번만 실행하고 행 번호로 결과를 찾는다."""
from datetime import date, datetime
from decimal import Decimal

import pytest

from generator.reference import SIDO
from lab import Lab, activity, company, grade, haksa, intern, job, student
from pipeline.sources import KST

NO = "2022010001"
GRADES = [      # (바꾼 값, 기대 사유)
    ({}, None), ({"SCORE": "100"}, None), ({"SCORE": "0"}, None), ({"SCORE": "100.01"}, "RANGE_INVALID"), ({"SCORE": "-0.01"}, "RANGE_INVALID"),
    ({"SCORE": "87.555"}, "TYPE_INVALID"), ({"SCORE": "구십"}, "TYPE_INVALID"), ({"SCORE": "1e2"}, "TYPE_INVALID"), ({"SCORE": None}, "REQUIRED_MISSING"), ({"SCORE": "   "}, "REQUIRED_MISSING"),
    ({"YR": "2025.0"}, None), ({"YR": "2025.5"}, "TYPE_INVALID"), ({"YR": "25"}, "RANGE_INVALID"), ({"GRD": "Z"}, "CODE_UNMAPPED"), ({"GRD": "F"}, None),
    ({"UPD_DT": "2026-12-01"}, "TYPE_INVALID"), ({"UPD_DT": "2026-02-30 10:00:00"}, "TYPE_INVALID"), ({"COURSE_CD": "G999"}, "REFERENCE_NOT_FOUND"),
    ({"STDNT_NO": "20220100"}, "TYPE_INVALID"), ({"STDNT_NO": "2022999999", "COURSE_CD": "G999"}, "STUDENT_NOT_FOUND"),
    # 셀에 붙은 줄바꿈과 탭. 09번 학생은 학적에 줄바꿈이 붙어 있고 여기에는 없다
    ({"SCORE": "87.5\n"}, None), ({"STDNT_NO": f"{NO}\r\n"}, None), ({"STDNT_NO": "2022010009"}, None), ({"SCORE": "\t\n"}, "REQUIRED_MISSING"), ({"SCORE": "8\n7"}, "TYPE_INVALID"),
    ({"SCORE": "1000"}, "TYPE_INVALID")]     # 정한 자릿수를 넘으면 범위보다 형식 오류가 먼저다
STUDENTS = [
    ({}, None), ({"TEL_NO": None, "EMAIL": None, "GRADE_YR": None}, None), ({"FRGN_YN": "y"}, "CODE_UNMAPPED"), ({"DEPT_CD": "999   "}, "REFERENCE_NOT_FOUND"),
    ({"STATUS_CD": "50   "}, "CODE_UNMAPPED"), ({"GRAD_DT": "2026"}, "TYPE_INVALID"), ({"GRAD_DT": "2026-02-20 09:30:00"}, "TYPE_INVALID"), ({"STDNT_NM": None}, "REQUIRED_MISSING"),
    ({"STDNT_NO": "2022010009\n"}, None), ({"STDNT_NM": "\t\n"}, "REQUIRED_MISSING"), ({"GRAD_DT": "2026-02-20\n"}, None), ({"STDNT_NO": "\t2022010012\u00a0\u3000"}, None),
    ({"STDNT_NO": "20220\n10013"}, "TYPE_INVALID"), ({"STATUS_CD": "10   ", "GRAD_DT": None}, None), ({}, None), ({"STDNT_NO": "2022010015", "EMAIL": "2022010015@example.invalid"}, "DUPLICATE_EXACT")]
ENROLLED = "2022010014"
COMPANIES = [
    ({}, None), ({"협약종료일": None, "시도": None}, None), ({"기업명": "#REF!"}, "TYPE_INVALID"), ({"협약종료일": "2023-12-31 00:00:00"}, "PERIOD_INVALID"),
    ({"기업번호": "123-45-67890"}, "TYPE_INVALID"), ({"시도": "#N/A"}, "TYPE_INVALID")]
TARGETS = [
    ({}, None), ({"목표값": "62.300000000000004"}, None), ({"목표값": "62.345"}, "TYPE_INVALID"), ({"지표코드": "UNKNOWN_RATE"}, "CODE_UNMAPPED"),
    ({"목표값": None, "기준연도": None, "기준값": None}, None), ({"목표값": "#DIV/0!"}, "TYPE_INVALID")]


@pytest.fixture(scope="module")
def world(spark, tmp_path_factory):
    lab = Lab(spark, tmp_path_factory.mktemp("lake"))
    lab.haksa = lab.run("HAKSA", **haksa([student(f"20220100{i:02}", **c) for i, (c, _) in enumerate(STUDENTS, 1)],
                                         ADVISOR=[{"STDNT_NO": NO, "PROF_NO": p, "START_DT": s, "END_DT": e} for p, s, e in (
                                             ("P10001", "2022-03-02 00:00:00", "2022-03-02 00:00:00"), ("P10001", "2023-03-02 00:00:00", "2023-03-01 00:00:00"),
                                             ("P99999", "2022-03-02 00:00:00", None))]))
    lab.grades = lab.run("HAKSA_GRADE", GRADE=[grade(i, c.pop("STDNT_NO", NO), **c) for i, (c, _) in enumerate(((dict(c), r) for c, r in GRADES), 1)])
    names = [n for group in SIDO.values() for n in group]
    lab.names = names
    lab.sido = lab.run("EMPLOYMENT", EMPLOYMENT=[job(i, NO, survey_year=str(1950 + i), work_sido=n) for i, n in enumerate(names, 1)]
                       + [job(901, f" {NO} ", survey_year="2090", employed_on="2026-12-24"), job(902, NO, survey_year="2091", updated_at="2026-06-01T01:00:00Z"),
                                                   job(903, NO, survey_year="2092"), job(904, NO, survey_year="2092", updated_at=None),
                                                   # 재학생의 등록. 유효한 행, 매핑되지 않은 행, 똑같은 중복, 그리고 열이 밀려 번호 칸에 학번이 들어온 행
                                                   job(905, ENROLLED), job(906, ENROLLED, survey_year="2025", work_sido="없는곳"),
                                                   job(907, ENROLLED, survey_year="2024"), job(908, ENROLLED, survey_year="2024"), job(ENROLLED, NO, survey_year="2093", work_sido="없는곳")])
    lab.industry = lab.run("INDUSTRY", COMPANY=[company(c.get("기업번호", f"C-{i:04}"), **{k: v for k, v in c.items() if k != "기업번호"}) for i, (c, _) in enumerate(COMPANIES, 1)],
                           COMPANY_ACTIVITY=[activity("C-0001"), activity("C-0001"), activity("C-0001", 활동유형="공동연구"), activity("C-0002", 내용="다른 내용"), activity("C-0002"),
                                             activity("C-0001", 활동유형="#REF!"), activity("C-9999", 활동유형=f"{NO} 상담"), activity("C-9999"), activity("C-9999", 활동유형="n22-01234 상담")],
                           INTERNSHIP=[intern(1, NO, "C-0001", 표준현장실습="예"), intern(2, NO, "C-0001", 연도="2025", 시작일="2026-02-28 00:00:00", 종료일="2026-02-28 00:00:00"),
                                       intern(3, NO, "C-0001", 연도="2026", 시작일="2026-03-01 00:00:00", 종료일="2026-03-01 00:00:00"),
                                       intern(4, NO, "C-0001", 실습번호="#REF!"), intern(5, NO, "C-9999", 실습번호=NO), intern(6, NO, "C-9999")],
                           KPI_TARGET=[{"연도": str(2010 + i), "지표코드": "EMP_RATE", "산식버전": "1", "목표값": "60", "기준연도": "2023", "기준값": "55.5", **c}
                                       for i, (c, _) in enumerate(TARGETS)])
    return lab


@pytest.mark.parametrize("source, table, cases", (("haksa", "STUDENT", STUDENTS), ("grades", "GRADE", GRADES), ("industry", "COMPANY", COMPANIES), ("industry", "KPI_TARGET", TARGETS)))
def test_reasons(world, source, table, cases):
    found = getattr(world, source).reasons(table)
    assert {i: found.get(i) for i in range(1, len(cases) + 1)} == {i: reason for i, (_, reason) in enumerate(cases, 1)}


def test_converted_values(world):
    grades = {r["grade_id"]: r for r in world.grades.valid("GRADE")}
    key = grades[1].pop("student_key")
    assert grades[1] == {"grade_id": 1, "course_code": "G001", "year": 2025, "term": "2", "raw_score": Decimal("87.50"), "letter_grade": "B+", "is_passed": True,
                         "updated_at": datetime(2026, 12, 1, 10, tzinfo=KST)}
    assert len(key) == 36 and grades[15]["is_passed"] is False and grades[11]["year"] == 2025
    people = {r["student_key"]: r for r in world.haksa.valid("STUDENT")}
    assert people[key]["department_key"] == "010" and people[key]["graduated_on"] == date(2026, 2, 20) and people[key]["is_foreign"] is False
    assert "full_name" not in people[key] and "number" not in people[key]
    contact = {r["student_key"]: r for r in world.haksa.read("lake-pii", "student")}[key]
    assert (contact["student_no"], contact["full_name"], contact["phone"]) == (NO, "홍길동", "000-1234-5678")
    targets = {r["year"]: r["target_value"] for r in world.industry.valid("KPI_TARGET")}
    assert targets == {2010: Decimal("60"), 2011: Decimal("62.30"), 2014: None}


def test_student_key_matches_the_design(world):
    """설계서 5장: HMAC-SHA256(비밀키, '대학코드|학번')의 앞 128비트"""
    import hashlib
    import hmac
    import uuid

    from lab import SECRET
    expected = str(uuid.UUID(bytes=hmac.new(SECRET.encode(), f"GAON|{NO}".encode(), hashlib.sha256).digest()[:16]))
    assert expected in {r["student_key"] for r in world.haksa.valid("STUDENT")} and expected in {r["student_key"] for r in world.sido.valid("EMPLOYMENT")}


def test_val32_sido_names(world):
    """같은 시·도의 여러 표기가 같은 코드가 된다"""
    rows, expected = {r["record_id"]: r for r in world.sido.valid("EMPLOYMENT")}, {name: code for code, group in SIDO.items() for name in group}
    assert {n: rows[i]["work_sido_code"] for i, n in enumerate(world.names, 1)} == expected
    assert {expected[n] for n in ("부산", "부산시", "부산광역시")} == {"KR-26"}
    assert expected["강원도"] == expected["강원특별자치도"] and expected["전라북도"] == expected["전북특별자치도"]
    assert rows[902]["updated_at"] == datetime(2026, 6, 1, 10, tzinfo=KST)       # UTC로 적힌 시각


def test_duplicate_of_a_broken_row(world):
    """업무 값은 같고 수정 시각만 빈 행이 섞이면, 한 키가 유효와 격리에 함께 있지 않도록 둘 다 격리한다"""
    n = len(world.names)
    assert world.sido.reasons("EMPLOYMENT") == {n + 3: "DUPLICATE_CONFLICT", n + 4: "REQUIRED_MISSING", n + 6: "CODE_UNMAPPED", n + 8: "DUPLICATE_EXACT", n + 9: "CODE_UNMAPPED"}


def test_only_valid_rows_have_warnings(world):
    """경고의 건수와 저장한 목록이 같다. 격리한 행은 사유가 이미 있으므로 경고를 붙이지 않는다"""
    n = len(world.names)
    assert {r["row_no"] for r in world.sido.read("lake-quarantine", "EMPLOYMENT/warnings")} == {n + 5, n + 7}
    assert world.sido.counts["EMPLOYMENT"]["warnings"] == 2


def test_same_student_twice_is_not_a_lost_graduate(world):
    """똑같은 중복으로 빠진 행은 1명이 유효로 남으므로 '졸업자 격리'가 아니다"""
    lost = [i for i, (c, reason) in enumerate(STUDENTS, 1) if reason and reason != "DUPLICATE_EXACT" and "STATUS_CD" not in c]
    assert world.haksa.graduate_quarantined == len(lost) == 7


def test_spaces_around_values(world):
    """줄바꿈, 탭, 전각 공백이 붙은 학번도 같은 학생이다"""
    numbers = {r["student_no"] for r in world.haksa.read("lake-pii", "student")}
    assert {"2022010009", "2022010012"} <= numbers and all(n == n.strip() for n in numbers)


def test_advisors_and_industry_rules(world):
    assert world.haksa.reasons("ADVISOR") == {2: "PERIOD_INVALID", 3: "REFERENCE_NOT_FOUND"}
    assert world.industry.reasons("COMPANY_ACTIVITY") == {2: "DUPLICATE_EXACT", 4: "DUPLICATE_CONFLICT", 5: "DUPLICATE_CONFLICT", 6: "TYPE_INVALID", 7: "COMPANY_NOT_FOUND", 8: "COMPANY_NOT_FOUND", 9: "COMPANY_NOT_FOUND"}
    assert world.industry.reasons("INTERNSHIP") == {1: "CODE_UNMAPPED", 4: "TYPE_INVALID", 5: "TYPE_INVALID", 6: "COMPANY_NOT_FOUND"}     # 2월 28일은 2025학년도, 3월 1일은 2026학년도


def test_open_keys(world):
    """격리 목록에 보여줄 키. 학번과 교번이 들어가는 표에는 없다"""
    assert {r["row_no"]: r["source_record_id"] for r in world.grades.bad("GRADE")}[4] == "4"
    assert {r["source_record_id"] for r in world.haksa.bad("STUDENT") + world.haksa.bad("ADVISOR")} == {None}
    assert {r["row_no"]: r["source_record_id"] for r in world.industry.bad("COMPANY_ACTIVITY")}[2] == "C-0001|2026-05-01|기술자문"
    assert {r["row_no"]: r["source_record_id"] for r in world.industry.bad("COMPANY")}[5] is None      # 형식이 틀린 값은 남기지 않는다
    assert {r["row_no"]: r["source_record_id"] for r in world.industry.bad("INTERNSHIP")} == {1: "I-00001", 4: None, 5: None, 6: "I-00006"}
    found = {r["row_no"]: r["source_record_id"] for r in world.industry.bad("COMPANY_ACTIVITY")}
    assert (found[6], found[7], found[8], found[9]) == (None, None, "C-9999|2026-05-01|기술자문", None)     # 엑셀 오류값, 학번, 다른 대학의 학번
    found, n = {r["row_no"]: r["source_record_id"] for r in world.sido.bad("EMPLOYMENT")}, len(world.names)
    assert (found[n + 6], found[n + 9]) == ("906", None)
