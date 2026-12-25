"""오류를 하나씩 넣은 작은 표본 (VAL-01~21). 기대값은 시험 목록 4장의 표를 손으로 옮긴 것이다."""
from collections import Counter

import pytest

from lab import Lab, activity, company, grade, haksa, intern, job, student
from pipeline.gate import YEAR_COUNTS

NO = {f"VAL-{n:02}": f"20220100{n:02}" for n in range(1, 22)}       # 오류마다 다른 학생
STUDY = {"outcome_code": "X01", "company_name": None, "work_sido": None, "employed_on": None}
QUARANTINED, UNREGISTERED, EMPLOYED = "UNKNOWN_QUARANTINED", "UNKNOWN_UNREGISTERED", "EMP_HEALTH_INS"

# 번호: (취업 등록 행의 변경 목록, 기대 사유 목록(행 순서, None은 유효), 그 졸업자의 최종 상태)
JOBS = {
    "VAL-01": ([{"student_no": None}], ["REQUIRED_MISSING"], UNREGISTERED),
    "VAL-02": ([{"employed_on": "2026-13-45"}], ["TYPE_INVALID"], QUARANTINED),
    "VAL-04": ([{"outcome_code": "Z99"}], ["CODE_UNMAPPED"], QUARANTINED),
    "VAL-05": ([{"work_sido": "부산특별자치도"}], ["CODE_UNMAPPED"], QUARANTINED),
    "VAL-06": ([{"work_sido": None}], [None], EMPLOYED),
    "VAL-07": ([{}, {}, {}], [None, "DUPLICATE_EXACT", "DUPLICATE_EXACT"], EMPLOYED),
    "VAL-08": ([{}, {"record_id": "9999", "updated_at": "2026-06-01T10:00:02+09:00"}], ["DUPLICATE_EXACT", None], EMPLOYED),
    "VAL-09": ([{}, STUDY], ["DUPLICATE_CONFLICT"] * 2, QUARANTINED),
    "VAL-10": ([{}, {}, STUDY], ["DUPLICATE_CONFLICT"] * 3, QUARANTINED),
    "VAL-11": ([{}, {"outcome_code": "Z99"}], ["DUPLICATE_CONFLICT", "CODE_UNMAPPED"], QUARANTINED),
    "VAL-12": ([{"student_no": "2022999999"}], ["STUDENT_NOT_FOUND"], UNREGISTERED),
    "VAL-13": ([{}], [None], None),
    "VAL-14": ([{**STUDY, "outcome_code": "X04"}], ["FOREIGN_CONFLICT"], QUARANTINED),
    "VAL-15": ([], [], UNREGISTERED),
    "VAL-16": ([{}], ["PARENT_QUARANTINED"], None),
    "VAL-21": ([{"student_no": None, "outcome_code": "Z99"}], ["REQUIRED_MISSING"], UNREGISTERED),
}


@pytest.fixture(scope="module")
def world(spark, tmp_path_factory):
    """모든 오류를 한 번에 넣고 원천마다 한 번만 실행한다"""
    lab = Lab(spark, tmp_path_factory.mktemp("lake"))
    enrolled = {"STATUS_CD": "10   ", "GRAD_DT": None}
    students = [student(no, **(enrolled if v in ("VAL-13", "VAL-03", "VAL-17", "VAL-18", "VAL-19", "VAL-20") else {"GRAD_DT": None} if v == "VAL-16" else {})) for v, no in NO.items()]
    lab.haksa = lab.run("HAKSA", **haksa(students, ADVISOR=[{"STDNT_NO": NO[v], "PROF_NO": "P10001", "START_DT": "2022-03-02 00:00:00"} for v in ("VAL-15", "VAL-16")]))
    lab.grades = lab.run("HAKSA_GRADE", GRADE=[grade(1, NO["VAL-15"]), grade(2, NO["VAL-16"]), grade(3, NO["VAL-03"], SCORE="120")])
    lab.run("LMS", LMS_COURSE=[{"course_id": "1", "course_name": "온라인"}], PROGRAM=[{"program_id": "1", "program_name": "캠프", "year": "2025"}])
    lab.lms = lab.run("LMS_ENROLL", LMS_ENROLLMENT=[{"enrollment_id": "1", "student_no": NO["VAL-16"], "course_id": "1", "enrolled_on": "2025-03-02", "status": "C",
                                                     "progress_pct": "100", "updated_at": "2025-06-01 10:00:00+09:00"}],
                      PROGRAM_PARTICIPATION=[{"participation_id": "1", "student_no": NO["VAL-16"], "program_id": "1", "status": "C", "updated_at": "2025-06-01 10:00:00+09:00"}])
    lab.jobs, rows = {}, []
    for case, (changes, _, _) in JOBS.items():
        lab.jobs[case] = [len(rows) + i for i in range(1, len(changes) + 1)]
        same = job(len(rows) + 1, NO[case])         # 똑같은 중복은 행 번호까지 같다
        rows += [{**same, **c, **({"record_id": str(1000 + len(rows) + i)} if c and "record_id" not in c and i else {})} for i, c in enumerate(changes)]
    lab.employment = lab.run("EMPLOYMENT", EMPLOYMENT=rows)
    lab.industry = lab.run("INDUSTRY", COMPANY=[company("C-0001"), company("C-0002"), company("C-0002", 기업명="다른 이름")], COMPANY_ACTIVITY=[activity("C-0001"), activity("C-0002")],
                           INTERNSHIP=[intern(1, NO["VAL-15"], "C-0001"), intern(2, NO["VAL-16"], "C-0001"), intern(3, NO["VAL-17"], "C-9999"),
                                       intern(4, NO["VAL-18"], "C-0001", 종료일="2025-06-30 00:00:00"),
                                       intern(5, NO["VAL-19"], "C-0001", 연도="2026", 시작일="2026-02-02 00:00:00", 종료일="2026-02-27 00:00:00"),
                                       intern(6, NO["VAL-20"], "C-0002")])
    lab.key_of = {r["student_no"]: r["student_key"] for r in lab.haksa.read("lake-pii", "student")}
    lab.outcome = {r["student_key"]: r for r in lab.employment.read("lake-refined", "graduate_outcome")}
    lab.employment_reasons = lab.employment.reasons("EMPLOYMENT")
    return lab


@pytest.mark.parametrize("case", JOBS)
def test_employment_errors(world, case):
    _, expected, final = JOBS[case]
    assert [world.employment_reasons.get(n) for n in world.jobs[case]] == expected
    found = world.outcome.get(world.key_of.get(NO[case]))
    assert (found and found["outcome_code"]) == final


def test_val06_empty_sido_is_unknown_place(world):
    row = world.outcome[world.key_of[NO["VAL-06"]]]
    assert row["work_sido_code"] is None and row["company_name"] == "가상산업"


def test_val10_conflict_is_one_key(world):
    """같은 키의 3행은 격리 키 1개, 똑같은 중복은 격리 키가 아니다. 학번이 빈 행은 키로 세지 않는다"""
    c = world.employment.counts["EMPLOYMENT"]
    reasons = Counter(r for _, expected, _ in JOBS.values() for r in expected)
    assert c["read"] == sum(reasons.values()) and c["loaded"] == reasons[None] == c["valid"]
    assert (c["cause"], c["derived"]) == (sum(n for r, n in reasons.items() if r and r != "PARENT_QUARANTINED"), 1)
    # VAL-02, 04, 05, 09, 10, 11, 12, 14, 16
    assert c["quarantined"] == 9


def test_val56_counts_by_survey_year(world):
    """조사연도별 건수. 연도가 비었거나 형식이나 범위가 틀린 행은 연도 없이 한데 모인다. 합하면 전체와 같다"""
    a, b, c, d, e, f = list(NO.values())[:6]
    rows = [job(1, a), job(1, a), job(2, b, outcome_code="Z99"), job(3, c, survey_year="2025"), job(4, NO["VAL-16"], survey_year="2025"),
            job(5, d, survey_year=None), job(6, e, survey_year="26년"), job(7, f, survey_year="99999"), job(8, "2022999999", survey_year="1026", outcome_code="Z99"),
            job(9, None, survey_year="99999")]          # 앞선 열의 오류가 먼저 걸려도 이 연도를 쓰지 않는다
    run = world.branch("HAKSA").run("EMPLOYMENT", EMPLOYMENT=rows)
    found = run.counts["EMPLOYMENT"]
    assert sorted(((y["survey_year"], *(y[n] for n in YEAR_COUNTS)) for y in found["years"]), key=str) == [(2025, 2, 1, 0, 1, 0), (2026, 3, 1, 2, 0, 0), (None, 5, 0, 5, 0, 0)]
    assert tuple(found[n] for n in YEAR_COUNTS) == (10, 2, 7, 1, 0)
    # 표본 전체에서도 합계가 맞고, 다른 표는 연도별로 세지 않는다
    every = world.employment.counts["EMPLOYMENT"]
    assert all(sum(y[n] for y in every["years"]) == every[n] for n in YEAR_COUNTS) and "years" not in world.haksa.counts["STUDENT"]


def test_val13_warning(world):
    assert world.employment.counts["EMPLOYMENT"]["warnings"] == 1
    (row,) = world.employment.read("lake-quarantine", "EMPLOYMENT/warnings")
    assert (row["row_no"], row["warning"]) == (world.jobs["VAL-13"][0], "STUDENT_NOT_GRADUATED")


def test_val16_parent_quarantined(world):
    """졸업일이 빈 졸업자를 가리키는 모든 행이 파생 격리된다"""
    assert world.haksa.reasons("STUDENT") == {16: "REQUIRED_MISSING"} and world.haksa.graduate_quarantined == 1
    assert world.haksa.reasons("ADVISOR") == {2: "PARENT_QUARANTINED"}
    assert world.grades.reasons("GRADE") == {2: "PARENT_QUARANTINED", 3: "RANGE_INVALID"}        # 3번은 VAL-03
    assert world.lms.reasons("LMS_ENROLLMENT") == world.lms.reasons("PROGRAM_PARTICIPATION") == {1: "PARENT_QUARANTINED"}
    assert world.haksa.counts["ADVISOR"]["derived"] == 1 and world.haksa.counts["ADVISOR"]["cause"] == 0


def test_val17_to_val20_industry(world):
    assert world.industry.reasons("COMPANY") == {2: "DUPLICATE_CONFLICT", 3: "DUPLICATE_CONFLICT"}
    assert world.industry.reasons("COMPANY_ACTIVITY") == {2: "PARENT_QUARANTINED"}
    assert world.industry.reasons("INTERNSHIP") == {2: "PARENT_QUARANTINED", 3: "COMPANY_NOT_FOUND", 4: "PERIOD_INVALID", 5: "YEAR_MISMATCH", 6: "PARENT_QUARANTINED"}


def test_val21_other_reasons_are_kept_for_reference(world):
    row = next(r for r in world.employment.bad("EMPLOYMENT") if r["row_no"] == world.jobs["VAL-21"][0])
    assert (row["column_name"], row["raw"].get("student_no")) == ("student_no", None)
    assert [(r["reason"], r["column"]) for r in row["other_reasons"]] == [("CODE_UNMAPPED", "outcome_code")]


def test_personal_data_stays_in_its_place(world):
    """lake-refined에는 학번과 이름이 없고, 격리 목록은 원래 값(raw) 밖에 학번을 남기지 않는다"""
    for folder in (world.root / "lake-refined").iterdir():
        frame = world.spark.read.option("recursiveFileLookup", "true").parquet(f"file://{folder}") if folder.name != "row_state" else None
        text = str(frame.collect()) if frame else ""
        assert not any(no in text for no in NO.values()) and "홍길동" not in text, folder.name
    for result, tables in ((world.haksa, ("STUDENT", "ADVISOR")), (world.grades, ("GRADE",)), (world.employment, ("EMPLOYMENT",)), (world.industry, ("INTERNSHIP",))):
        for table in tables:
            for row in result.bad(table):
                assert not any(no in str({k: v for k, v in row.items() if k != "raw"}) for no in (*NO.values(), "2022999999"))
