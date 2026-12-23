"""원천 시스템의 코드와 규모. 파이프라인의 매핑 설정과 일부러 공유하지 않는다.
같은 파일을 쓰면 매핑이 틀려도 생성과 정제가 함께 틀려 시험이 통과하기 때문이다."""
from dataclasses import dataclass
from datetime import date, datetime

SEED = 20261223
AS_OF = date(2026, 12, 23)
# 기본 세트의 모든 수정 시각은 이보다 빠르다. 7일치 변경 이력(12월 17~23일)이 그 뒤에 이어진다
LAST_UPDATE = datetime(2026, 12, 16, 18, 0)
GRADUATION_YEARS = (2024, 2025, 2026)
FIRST_ACTIVITY_YEAR = 2023      # LMS, 비교과, 산학협력 자료가 있는 첫 학년도
THIS_YEAR = 2026                # 진행 중인 학년도

# 표의 이름은 서비스 DB의 격리 목록(quarantine_item.source_table)과 같다
KEYS = {
    "DEPT": ("DEPT_CD",), "PROFESSOR": ("PROF_NO",), "STUDENT": ("STDNT_NO",), "ADVISOR": ("STDNT_NO", "PROF_NO", "START_DT"),
    "COURSE": ("COURSE_CD",), "GRADE": ("GRADE_ID",),
    "LMS_COURSE": ("course_id",), "LMS_ENROLLMENT": ("enrollment_id",), "PROGRAM": ("program_id",),
    "PROGRAM_PARTICIPATION": ("participation_id",),
    "EMPLOYMENT": ("student_no", "survey_year"),
    "COMPANY": ("기업번호",), "COMPANY_ACTIVITY": ("기업번호", "활동일", "활동유형"), "INTERNSHIP": ("실습번호",), "KPI_TARGET": ("연도", "지표코드"),
}
STUDENT_COLUMN = {"STUDENT": "STDNT_NO", "ADVISOR": "STDNT_NO", "GRADE": "STDNT_NO", "LMS_ENROLLMENT": "student_no",
                  "PROGRAM_PARTICIPATION": "student_no", "EMPLOYMENT": "student_no", "INTERNSHIP": "학번"}

OUTCOMES = {  # 표준 코드: (가온, 누리)
    "EMP_HEALTH_INS": ("E01", "EMP-HI"), "EMP_OVERSEAS": ("E02", "EMP-OV"), "EMP_AGRICULTURE": ("E03", "EMP-AG"),
    "EMP_ARTIST": ("E04", "EMP-AR"), "EMP_FOUNDER": ("E05", "EMP-FD"), "EMP_FREELANCER": ("E06", "EMP-FR"),
    "EXC_FURTHER_STUDY": ("X01", "EXC-GS"), "EXC_MILITARY": ("X02", "EXC-ML"), "EXC_UNABLE": ("X03", "EXC-UN"),
    "EXC_FOREIGN": ("X04", "EXC-FS"), "EXC_APPROVED": ("X05", "EXC-AP"), "NOT_EMPLOYED": ("N01", "NOT-EM"), "UNKNOWN": ("U01", "UNK"),
}
STATUSES = {"ENROLLED": ("10", "ENR"), "ON_LEAVE": ("20", "LOA"), "COMPLETED": ("30", "CMP"), "GRADUATED": ("40", "GRD"), "WITHDRAWN": ("90", "WTH")}
LMS_STATES = {"IN_PROGRESS": ("P", "ING"), "COMPLETED": ("C", "DONE"), "DROPPED": ("D", "DROP")}
INTERN_STATES = {"IN_PROGRESS": ("진행", "실습중"), "COMPLETED": ("수료", "이수"), "DROPPED": ("중도포기", "포기")}

SIDO = {  # 원천에 섞여 있는 표기. 앞의 것이 더 자주 나온다
    "KR-11": ("서울", "서울특별시", "서울시"), "KR-26": ("부산", "부산광역시", "부산시"), "KR-27": ("대구", "대구광역시"),
    "KR-28": ("인천", "인천광역시"), "KR-29": ("광주", "광주광역시"), "KR-30": ("대전", "대전광역시"), "KR-31": ("울산", "울산광역시"),
    "KR-41": ("경기", "경기도"), "KR-42": ("강원", "강원도", "강원특별자치도"), "KR-43": ("충북", "충청북도"), "KR-44": ("충남", "충청남도"),
    "KR-45": ("전북", "전라북도", "전북특별자치도"), "KR-46": ("전남", "전라남도"), "KR-47": ("경북", "경상북도"),
    "KR-48": ("경남", "경상남도"), "KR-49": ("제주", "제주특별자치도"), "KR-50": ("세종", "세종특별자치시"),
}


@dataclass(frozen=True)
class Dept:
    code: str
    name: str
    college: str
    quota: int          # 입학정원
    enrolled: int       # 재학생
    graduates: int      # 졸업연도마다 졸업자
    job_bonus: float    # 학과별 취업 확률의 차이


@dataclass(frozen=True)
class University:
    code: str
    index: int          # 코드 표에서 몇 번째 열인지
    sido: str
    encoding: str
    depts: tuple
    registered: int     # 졸업연도마다 취업 등록 건수
    others: dict        # 재학·졸업이 아닌 학생 수
    summer_graduates: int   # 2026년 8월 졸업자. 졸업연도 2027이라 아직 조사 전이다
    companies: int
    interns: int        # 학년도마다 현장실습 건수


GAON = University("GAON", 0, "KR-26", "utf-8", (
    Dept("010", "컴퓨터공학과", "공과대학", 150, 610, 150, 0.08), Dept("020", "기계공학과", "공과대학", 130, 520, 128, 0.05),
    Dept("030", "전기전자공학과", "공과대학", 120, 480, 118, 0.05), Dept("040", "경영학과", "경영대학", 130, 520, 128, 0.0),
    Dept("050", "간호학과", "보건대학", 90, 360, 88, 0.18), Dept("060", "사회복지학과", "사회과학대학", 70, 280, 69, -0.04),
    Dept("070", "디자인학과", "예술대학", 50, 200, 50, -0.12), Dept("080", "해양문화콘텐츠학과", "예술대학", 8, 30, 4, -0.05),
), 720, {"ON_LEAVE": 80, "COMPLETED": 35, "WITHDRAWN": 20}, 12, 90, 360)
NURI = University("NURI", 1, "KR-48", "cp949", (
    Dept("D01", "소프트웨어학과", "공학부", 110, 440, 108, 0.06), Dept("D02", "스마트제조공학과", "공학부", 100, 400, 98, 0.08),
    Dept("D03", "식품생명학과", "자연과학부", 80, 320, 78, -0.02), Dept("D04", "경영학과(야간)", "인문사회부", 70, 280, 69, 0.02),
    Dept("D05", "유아교육과", "인문사회부", 60, 240, 59, 0.10), Dept("D06", "관광학과", "인문사회부", 50, 200, 49, -0.10),
    Dept("D07", "체육학과", "인문사회부", 25, 95, 25, -0.08), Dept("D08", "전통공예학과", "자연과학부", 7, 25, 4, -0.10),
), 480, {"ON_LEAVE": 50, "COMPLETED": 20, "WITHDRAWN": 15}, 8, 60, 240)
UNIVERSITIES = {u.code: u for u in (GAON, NURI)}


def academic_year(day):
    return day.year - (day.month <= 2)


def graduation_year(day):
    return day.year + (day.month >= 3)
