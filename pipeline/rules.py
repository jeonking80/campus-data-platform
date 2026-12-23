"""표마다 어떤 열을 어떻게 검사하고 어떤 이름으로 남기는지 적은 규칙표 (데이터 설계서 3·4·7장).
Glue 이미지에서도 쓰므로 표준 라이브러리만 사용한다."""
import tomllib
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).parent


@dataclass(frozen=True)
class Column:
    source: str
    name: str
    kind: str                   # text, int, decimal(p,s), date, timestamp, code:이름, 형식을 정한 키(student, professor, company, internship)
    required: bool = True
    low: int = None
    high: int = None
    pii: bool = False           # lake-refined에 남기지 않는 열


@dataclass(frozen=True)
class Rule:
    table: str                  # 정제 테이블의 이름
    columns: tuple
    keys: tuple                 # 업무 키. 원천의 열 이름
    parents: tuple = ()         # (열, 부모 표, 없을 때의 사유). 앞에 적은 것부터 검사한다
    period: tuple = ()          # (시작, 종료). 정제한 열 이름
    ignored: tuple = ()         # 중복인지 비교할 때 빼는 열
    modified: str = None        # 있으면 바뀐 행만 읽는 증분 원천


def _c(spec):
    """'원천 이름 형식 [옵션]' 한 줄을 Column으로 바꾼다. ?는 비어 있어도 되는 열, 숫자 둘은 범위"""
    source, name, kind, *options = spec.split()
    numbers = [int(o) for o in options if o.lstrip("-").isdigit()]
    low, high = numbers or (None, None)
    return Column(source, name, kind, "?" not in options, low, high, "pii" in options)


def _rule(table, keys, columns, **options):
    return Rule(table, tuple(_c(line) for line in columns.strip().splitlines()), tuple(keys.split()), **options)


YEAR = "1900 2100"
STUDENT, COMPANY = "STUDENT_NOT_FOUND", "COMPANY_NOT_FOUND"
REFERENCE = "REFERENCE_NOT_FOUND"       # 학과, 교수, 교과목, LMS 과정, 비교과 프로그램

RULES = {
    "DEPT": _rule("department", "DEPT_CD", """
        DEPT_CD department_key text
        DEPT_NM name text
        COLLEGE_NM college text
        ENTR_QUOTA admission_quota int ? 0 100000"""),
    "PROFESSOR": _rule("professor", "PROF_NO", """
        PROF_NO professor_key professor
        DEPT_CD department_key text
        EMP_YN is_active code:yn""", parents=(("DEPT_CD", "DEPT", REFERENCE),)),
    "STUDENT": _rule("student", "STDNT_NO", f"""
        STDNT_NO student_key student
        STDNT_NM full_name text pii
        DEPT_CD department_key text
        STATUS_CD status_code code:status
        GRADE_YR grade_level int ? 1 6
        ENTR_YR admission_year int {YEAR}
        GRAD_DT graduated_on date ?
        FRGN_YN is_foreign code:yn
        TEL_NO phone text ? pii
        EMAIL email text ? pii
        UPD_DT updated_at timestamp""", parents=(("DEPT_CD", "DEPT", REFERENCE),)),
    "ADVISOR": _rule("advisor_assignment", "STDNT_NO PROF_NO START_DT", """
        STDNT_NO student_key student
        PROF_NO professor_key professor
        START_DT started_on date
        END_DT ended_on date ?""", parents=(("STDNT_NO", "STUDENT", STUDENT), ("PROF_NO", "PROFESSOR", REFERENCE)), period=("started_on", "ended_on")),
    "COURSE": _rule("course", "COURSE_CD", """
        COURSE_CD course_code text
        COURSE_NM name text
        CREDIT credits decimal(3,1) 0 30"""),
    "GRADE": _rule("grade", "GRADE_ID", f"""
        GRADE_ID grade_id int
        STDNT_NO student_key student
        COURSE_CD course_code text
        YR year int {YEAR}
        TERM term text
        SCORE raw_score decimal(5,2) 0 100
        GRD letter_grade code:letter
        UPD_DT updated_at timestamp""", parents=(("STDNT_NO", "STUDENT", STUDENT), ("COURSE_CD", "COURSE", REFERENCE)), modified="UPD_DT"),
    "LMS_COURSE": _rule("lms_course", "course_id", """
        course_id course_id int
        course_name name text"""),
    "PROGRAM": _rule("program", "program_id", f"""
        program_id program_id int
        program_name name text
        year year int {YEAR}"""),
    "LMS_ENROLLMENT": _rule("lms_enrollment", "enrollment_id", """
        enrollment_id enrollment_id int
        student_no student_key student
        course_id course_id int
        enrolled_on enrolled_on date
        status status_code code:activity
        progress_pct progress_pct decimal(5,2) 0 100
        completed_at completed_at timestamp ?
        updated_at updated_at timestamp""",
        parents=(("student_no", "STUDENT", STUDENT), ("course_id", "LMS_COURSE", REFERENCE)), modified="updated_at"),
    "PROGRAM_PARTICIPATION": _rule("program_participation", "participation_id", """
        participation_id participation_id int
        student_no student_key student
        program_id program_id int
        status status_code code:activity
        updated_at updated_at timestamp""",
        parents=(("student_no", "STUDENT", STUDENT), ("program_id", "PROGRAM", REFERENCE)), modified="updated_at"),
    "EMPLOYMENT": _rule("employment", "student_no survey_year", f"""
        record_id record_id int
        student_no student_key student
        survey_year survey_year int {YEAR}
        outcome_code outcome_code code:outcome
        company_name company_name text ?
        work_sido work_sido_code code:sido ?
        employed_on employed_on date ?
        updated_at updated_at timestamp""", parents=(("student_no", "STUDENT", STUDENT),), ignored=("record_id", "updated_at")),
    "COMPANY": _rule("company", "기업번호", """
        기업번호 company_key company
        기업명 name text
        시도 sido_code code:sido ?
        협약시작일 agreement_from date
        협약종료일 agreement_to date ?""", period=("agreement_from", "agreement_to")),
    "COMPANY_ACTIVITY": _rule("company_activity", "기업번호 활동일 활동유형", """
        기업번호 company_key company
        활동일 held_on date
        활동유형 activity_type text
        내용 content text ?""", parents=(("기업번호", "COMPANY", COMPANY),)),
    "INTERNSHIP": _rule("internship", "실습번호", f"""
        실습번호 internship_id internship
        학번 student_key student
        기업번호 company_key company
        연도 year int {YEAR}
        시작일 started_on date
        종료일 ended_on date
        상태 status_code code:internship
        표준현장실습 is_standard code:yn""", parents=(("학번", "STUDENT", STUDENT), ("기업번호", "COMPANY", COMPANY)), period=("started_on", "ended_on")),
    "KPI_TARGET": _rule("kpi_target", "연도 지표코드", f"""
        연도 year int {YEAR}
        지표코드 metric_code code:metric
        산식버전 formula_version int 1 1000
        목표값 target_value decimal(14,2) ?
        기준연도 base_year int ? {YEAR}
        기준값 base_value decimal(14,2) ?"""),
}
# 원천마다 앞에 적은 표부터 검사한다. 뒤의 표가 앞의 표를 참조한다
ORDER = {
    "HAKSA": ("DEPT", "PROFESSOR", "STUDENT", "ADVISOR", "COURSE"), "HAKSA_GRADE": ("GRADE",),
    "LMS": ("LMS_COURSE", "PROGRAM"), "LMS_ENROLL": ("LMS_ENROLLMENT", "PROGRAM_PARTICIPATION"),
    "EMPLOYMENT": ("EMPLOYMENT",), "INDUSTRY": ("COMPANY", "COMPANY_ACTIVITY", "INTERNSHIP", "KPI_TARGET"),
}
SOURCE_OF = {table: source for source, tables in ORDER.items() for table in tables}
# 원천의 키가 개인과 무관한 번호인 표. 격리 목록에 키를 보여줄 수 있다 (서비스 DB의 제약과 같다)
OPEN_KEYS = tuple(t for t in RULES if t not in ("PROFESSOR", "STUDENT", "ADVISOR"))


def folder(name, univ, run):
    """저장 경로. run: {as_of, run_id}. 실행마다 폴더가 다르다"""
    return f"{name}/univ={univ}/as_of={run['as_of']}/run={run['run_id']}"


def load(univ):
    """대학의 매핑과 공통 코드. {codes: {이름: {원천 값: 표준 값}}, formats: {이름: 정규식}, people: 모든 대학의 학번과 교번 정규식, sido: 대학 소재지}"""
    def read(path):
        return tomllib.loads(path.read_text(encoding="utf-8"))
    own, common = read(HERE / "universities" / f"{univ.lower()}.toml"), read(HERE / "codes.toml")
    sido = {name: code for code, names in common.pop("sido").items() for name in names}
    # 다른 대학의 학번이 섞여 들어와도 알아볼 수 있게 모든 대학의 형식을 모은다
    people = sorted({read(p)["formats"][k] for p in (HERE / "universities").glob("*.toml") for k in ("student", "professor")})
    return {"codes": {**common, **own["codes"], "sido": sido}, "formats": {**own["formats"], "company": r"C-\d{4}", "internship": r"I-\d{5}"}, "people": people, "sido": own["sido"]}
