"""원천 6개의 표와 읽는 방법. 값은 형을 바꾸지 않고 문자열로 돌려준다. 형 변환과 검사는 검증 단계에서 한다."""
import csv
import hashlib
import io
import json
import zipfile
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone

import openpyxl
import oracledb
import psycopg

KST = timezone(timedelta(hours=9))
OVERLAP = timedelta(days=3)         # 겹쳐 읽는 기간
BATCH = 500
MAX_EXCEL, MAX_UNZIPPED = 10 * 2**20, 100 * 2**20


class SourceUnavailable(Exception):
    """접속할 수 없거나 파일이 아직 없음. 기다렸다가 다시 시도한다"""


class SourceRejected(Exception):
    """잘린 파일이나 양식이 다른 파일. 다시 읽어도 같으므로 재시도하지 않는다. 문구에 원래 값을 넣지 않는다"""


@dataclass(frozen=True)
class Table:
    name: str               # 저장할 때의 이름. 격리 목록의 표 이름과 같다
    source_name: str        # 원천의 표나 시트 이름
    keys: tuple
    columns: tuple
    modified: str = None    # 증분 수집의 기준이 되는 수정 시각


def _table(name, source_name, keys, columns, modified=None):
    return Table(name, source_name, tuple(keys.split()), tuple(columns.split()), modified)


SOURCES = {
    "HAKSA": (
        _table("DEPT", "DEPT", "DEPT_CD", "DEPT_CD DEPT_NM COLLEGE_NM ENTR_QUOTA"),
        _table("PROFESSOR", "PROFESSOR", "PROF_NO", "PROF_NO DEPT_CD EMP_YN"),
        _table("STUDENT", "STUDENT", "STDNT_NO", "STDNT_NO STDNT_NM DEPT_CD STATUS_CD GRADE_YR ENTR_YR GRAD_DT FRGN_YN TEL_NO EMAIL UPD_DT"),
        _table("ADVISOR", "ADVISOR", "STDNT_NO PROF_NO START_DT", "STDNT_NO PROF_NO START_DT END_DT"),
        _table("COURSE", "COURSE", "COURSE_CD", "COURSE_CD COURSE_NM CREDIT")),
    "HAKSA_GRADE": (
        _table("GRADE", "GRADE", "GRADE_ID", "GRADE_ID STDNT_NO COURSE_CD YR TERM SCORE GRD UPD_DT", "UPD_DT"),),
    "LMS": (
        _table("LMS_COURSE", "course", "course_id", "course_id course_name"),
        _table("PROGRAM", "program", "program_id", "program_id program_name year")),
    "LMS_ENROLL": (
        _table("LMS_ENROLLMENT", "enrollment", "enrollment_id",
               "enrollment_id student_no course_id enrolled_on status progress_pct completed_at updated_at", "updated_at"),
        _table("PROGRAM_PARTICIPATION", "program_participation", "participation_id",
               "participation_id student_no program_id status updated_at", "updated_at")),
    "EMPLOYMENT": (
        _table("EMPLOYMENT", "employment.csv", "student_no survey_year",
               "record_id student_no survey_year outcome_code company_name work_sido employed_on updated_at"),),
    "INDUSTRY": (
        _table("COMPANY", "기업", "기업번호", "기업번호 기업명 시도 협약시작일 협약종료일"),
        _table("COMPANY_ACTIVITY", "활동", "기업번호 활동일 활동유형", "기업번호 활동일 활동유형 내용"),
        _table("INTERNSHIP", "현장실습", "실습번호", "실습번호 학번 기업번호 연도 시작일 종료일 상태 표준현장실습"),
        _table("KPI_TARGET", "사업목표", "연도 지표코드", "연도 지표코드 산식버전 목표값 기준연도 기준값")),
}
INCREMENTAL = {name for name, tables in SOURCES.items() if any(t.modified for t in tables)}


@dataclass(frozen=True)
class Window:
    """증분으로 읽을 수정 시각의 범위. start 이상 end 미만이고, 최초 실행이면 start가 없다"""
    start: datetime
    end: datetime

    @classmethod
    def of(cls, as_of, previous):
        end = midnight_after(as_of)
        return cls(midnight_after(previous) - OVERLAP if previous else None, end)


def midnight_after(day):
    return datetime.combine(day + timedelta(days=1), time(), KST)


@dataclass
class Extract:
    """한 원천에서 읽은 결과"""
    rows: dict = field(default_factory=dict)        # {표 이름: [(행 번호, 값, 값, ...)]}
    keys: dict = field(default_factory=dict)        # {표 이름: [(키, 수정 시각)]}. 전체 키 대조를 한 날에만 있다


def text(value):
    if value is None or value == "":
        return None                     # Oracle은 빈 문자열을 NULL로 저장한다. 다른 원천도 같게 맞춘다
    if isinstance(value, bool):
        return str(value).upper()
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


# ── 데이터베이스 ─────────────────────────────────────────

class Oracle:
    placeholder = ":{}"

    def __init__(self, user, password, dsn, schema):
        self.login, self.schema = {"user": user, "password": password, "dsn": dsn, "tcp_connect_timeout": 10}, schema

    @contextmanager
    def snapshot(self):
        """모든 조회가 같은 시점을 보는 읽기 전용 트랜잭션"""
        try:
            con = oracledb.connect(**self.login)
        except oracledb.Error as e:
            raise SourceUnavailable("학사 DB에 접속할 수 없음") from e
        try:
            with con.cursor() as cur:
                cur.outputtypehandler = self._exact_numbers
                cur.execute("set transaction read only")
                yield lambda sql, params=(): self._query(cur, sql, params)
        except oracledb.Error as e:
            if error_number(e) == "ORA-01466":      # 방금 구조가 바뀐 표는 잠시 뒤에 읽을 수 있다
                raise SourceUnavailable("학사 DB의 표 구조가 방금 바뀜") from e
            if any(getattr(a, "isrecoverable", False) for a in e.args) or not con.is_healthy():
                raise SourceUnavailable("학사 DB와의 연결이 끊어짐") from e
            raise
        finally:
            con.close()

    @staticmethod
    def _exact_numbers(cursor, column):
        if column.type_code is oracledb.DB_TYPE_NUMBER:
            return cursor.var(str, arraysize=cursor.arraysize)      # 실수로 바뀌며 생기는 오차를 막는다

    @staticmethod
    def _query(cur, sql, params):
        cur.arraysize = 5000
        cur.execute(sql, list(params))
        # CHAR의 뒤쪽 공백은 원천의 값이 아니라 자료형이 길이를 맞추려고 붙인 것이다
        fixed = [c.type_code in (oracledb.DB_TYPE_CHAR, oracledb.DB_TYPE_NCHAR) for c in cur.description]
        return [tuple(text(v.rstrip(" ") if f and v else v) for v, f in zip(r, fixed)) for r in cur]

    def moment(self, value):
        return value.replace(tzinfo=None)       # DATE에는 시간대가 없다. 한국 시간으로 적혀 있다


class Postgres:
    placeholder = "%s"

    def __init__(self, login, schema):
        self.login, self.schema = login, schema

    @contextmanager
    def snapshot(self):
        try:
            con = psycopg.connect(**self.login, options="-c timezone=Asia/Seoul")
        except psycopg.OperationalError as e:
            raise SourceUnavailable("LMS DB에 접속할 수 없음") from e
        try:
            con.isolation_level, con.read_only = psycopg.IsolationLevel.REPEATABLE_READ, True
            yield lambda sql, params=(): [tuple(map(text, r)) for r in con.execute(sql, list(params) or None)]
        except psycopg.OperationalError as e:
            if con.broken:
                raise SourceUnavailable("LMS DB와의 연결이 끊어짐") from e
            raise
        finally:
            con.close()

    def moment(self, value):
        return value


def read_database(db, tables, window=None, known=None):
    """known: {표 이름: {키: 수정 시각}}. 주면 전체 키 대조를 함께 한다"""
    result = Extract()
    with db.snapshot() as query:
        for t in tables:
            select, order = f"select {', '.join(t.columns)} from {db.schema}.{t.source_name}", " order by " + ", ".join(t.keys)
            if not t.modified:
                rows = query(select + order)
            else:
                limits = [(op, db.moment(v)) for op, v in ((">=", window.start), ("<", window.end)) if v]
                where = " and ".join(f"{t.modified} {op} {db.placeholder.format(i)}" for i, (op, _) in enumerate(limits, 1))
                rows = query(f"{select} where {where}{order}", [v for _, v in limits])
                if known is not None:
                    (key,) = t.keys
                    result.keys[t.name] = query(f"select {key}, {t.modified} from {db.schema}.{t.source_name}{order}")
                    seen = known.get(t.name, {})
                    # 증분 범위보다 오래됐는데 상태에 없거나 수정 시각이 다른 행만 다시 읽는다. 표기가 달라도 같은 시각이면 같다
                    missed = [k for k, modified in result.keys[t.name] if _moment(modified) < window.start and _moment(seen.get(k)) != _moment(modified)]
                    for i in range(0, len(missed), BATCH):
                        part = missed[i:i + BATCH]
                        marks = ", ".join(db.placeholder.format(n) for n in range(1, len(part) + 1))
                        rows += query(f"{select} where {key} in ({marks}){order}", [int(k) for k in part])
            result.rows[t.name] = [(i, *r) for i, r in enumerate(rows, 1)]
    return result


def error_number(e):
    """DB 오류 번호. 문구와 달리 원래 값이 들어 있지 않다"""
    if isinstance(e, oracledb.Error):
        return next((a.full_code for a in e.args if hasattr(a, "full_code")), None)
    return e.sqlstate if isinstance(e, psycopg.Error) else None


def _moment(value):
    """시간대가 없으면 한국 시간이다. 시각으로 읽을 수 없으면 None"""
    try:
        moment = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=KST)


# ── 파일 ─────────────────────────────────────────────

@dataclass(frozen=True)
class ReceivedFile:
    name: str
    body: bytes
    received_at: datetime

    @property
    def sha256(self):
        return hashlib.sha256(self.body).hexdigest()


def receive(path):
    try:
        return ReceivedFile(path.name, path.read_bytes(), datetime.fromtimestamp(path.stat().st_mtime, KST))
    except FileNotFoundError as e:
        raise SourceUnavailable(f"{path.name}이 아직 없음") from e


def parse_employment(body, manifest_body, encoding, as_of):
    """manifest와 다르면 전송 중 잘린 파일로 본다"""
    (table,) = SOURCES["EMPLOYMENT"]
    try:
        manifest = json.loads(manifest_body)
        expected = manifest["rows"], manifest["sha256"], manifest["as_of"]
        if type(expected[0]) is not int:        # True는 1과 같다고 비교된다
            raise TypeError
    except (ValueError, KeyError, TypeError) as e:
        raise SourceRejected("manifest.json의 형식이 다름") from e
    if hashlib.sha256(body).hexdigest() != expected[1]:
        raise SourceRejected("SHA-256이 manifest와 다름")
    if expected[2] != as_of.isoformat():
        raise SourceRejected("다른 기준일의 파일")
    try:
        lines = list(csv.reader(io.StringIO(body.decode(encoding), newline=""), strict=True))
    except (UnicodeDecodeError, csv.Error) as e:
        raise SourceRejected("CSV를 읽을 수 없음") from e
    if not lines or tuple(lines[0]) != table.columns:
        raise SourceRejected("열 이름이 양식과 다름")
    rows = lines[1:]
    if len(rows) != expected[0]:
        raise SourceRejected("행 수가 manifest와 다름")
    if wrong := next((i for i, r in enumerate(rows, 1) if len(r) != len(table.columns)), None):
        raise SourceRejected(f"{wrong}번째 행의 열 수가 다름")
    return Extract({table.name: [(i, *map(text, r)) for i, r in enumerate(rows, 1)]})


def industry_path(inbox, code):
    return inbox / code / "industry" / "industry.xlsx"


def parse_industry(body):
    """시트나 열 이름이 양식과 다르면 파일 전체를 거부한다"""
    if len(body) > MAX_EXCEL:
        raise SourceRejected("10MB를 넘는 파일")
    try:
        # 엑셀 파일은 압축 파일이다. 풀기 전에 적혀 있는 크기부터 본다. 파이썬은 적힌 크기까지만 푼다
        with zipfile.ZipFile(io.BytesIO(body)) as parts:
            entries = parts.infolist()
        if sum(e.file_size for e in entries) > MAX_UNZIPPED:
            raise SourceRejected("압축을 풀면 100MB를 넘는 파일")
        if any(e.filename.lower().endswith("vbaproject.bin") for e in entries):
            raise SourceRejected("매크로가 있는 파일")
        # 수식은 저장된 계산값을 읽는다. 시트의 내용은 행을 읽을 때 해석되므로 끝까지 읽어야 깨진 파일을 알 수 있다
        with closing(openpyxl.load_workbook(io.BytesIO(body), read_only=True, data_only=True)) as book:
            return _industry_rows(book)
    except SourceRejected:
        raise
    except Exception as e:                  # 깨진 파일은 라이브러리마다 다른 예외가 난다
        raise SourceRejected("엑셀 파일을 읽을 수 없음") from e


def _industry_rows(book):
    tables = SOURCES["INDUSTRY"]
    if sorted(book.sheetnames) != sorted(t.source_name for t in tables):
        raise SourceRejected("시트 이름이 양식과 다름")
    result = Extract()
    for t in tables:
        sheet = book[t.source_name]
        sheet.reset_dimensions()            # 파일에 적힌 크기 정보가 실제와 다를 수 있다
        lines = [tuple(text(v) for v in r) for r in sheet.iter_rows(values_only=True)]
        width = max((i for r in lines for i, v in enumerate(r, 1) if v), default=0)
        if width != len(t.columns) or lines[0][:width] != t.columns:
            raise SourceRejected(f"'{t.source_name}' 시트의 열 이름이 양식과 다름")
        # 빈 줄은 건너뛰되 행 번호는 시트의 순서를 지킨다
        result.rows[t.name] = [(i, *(r + (None,) * width)[:width]) for i, r in enumerate(lines[1:], 1) if any(r)]
    return result
