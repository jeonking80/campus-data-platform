"""정제한 표에서 지표를 계산하고 독립 검산과 비교한다 (지표 정의서). 결과는 소수 집단 비공개를 적용하기 전의 값이다.
비공개를 적용하기 전에는 어디에도 저장하거나 출력하지 않는다. 오류 문구에도 인원을 적지 않는다."""
import tomllib
from pathlib import Path

from . import rules
from .audit import audit
from .gate import Mismatch

HERE = Path(__file__).parent
SQL = (HERE / "metrics.sql").read_text(encoding="utf-8")
# 지표에 쓰는 정제 테이블: 원천. graduate_outcome은 취업 등록을 정제할 때 만든다
TABLES = {"department": "HAKSA", "student": "HAKSA", "lms_enrollment": "LMS_ENROLL", "program": "LMS", "program_participation": "LMS_ENROLL",
          "employment": "EMPLOYMENT", "graduate_outcome": "EMPLOYMENT", "company": "INDUSTRY", "company_activity": "INDUSTRY", "internship": "INDUSTRY", "kpi_target": "INDUSTRY"}
INDUSTRY = [t for t, source in TABLES.items() if source == "INDUSTRY"]
TYPES = {"student": "varchar", "text": "varchar", "company": "varchar", "internship": "varchar", "int": "bigint", "date": "date"}


def formulas(folder=HERE / "formulas"):
    """{산식 버전: 설정}"""
    return {int(p.stem): tomllib.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.toml"))}


def load(con, bucket, univ, runs):
    """정제한 표를 DuckDB의 메모리로 읽는다. bucket: 's3://lake-refined/'처럼 폴더 앞에 붙일 주소. runs: {원천: {as_of, run_id}}.
    승인된 산학협력 자료가 한 번도 없었으면 INDUSTRY를 뺀다"""
    for table, source in TABLES.items():
        if source in runs:
            # 경로의 as_of= 같은 이름이 열로 붙으면 안 된다
            con.execute(f"create or replace temp table {table} as select * from read_parquet($1, hive_partitioning = false)", [f"{bucket}{rules.folder(table, univ, runs[source])}/*.parquet"])
        else:
            con.execute(f"drop table if exists {table}")


def calculate(con, univ, as_of, graduate_quarantined, versions=None):
    """산식 버전마다 모든 지표의 행. 독립 검산과 하나라도 다르면 Mismatch"""
    home, tables, found = rules.load(univ)["sido"], _rows(con), []
    for version, formula in (versions or formulas()).items():
        rows = measure(con, univ, home, as_of, version, formula, graduate_quarantined)
        compare(rows, audit(tables, univ, home, as_of, formula))
        found += rows
    return found


def measure(con, univ, home, as_of, version, formula, graduate_quarantined):
    has_industry = _exists(con, "company")
    if not has_industry:
        for table in INDUSTRY:
            columns = next(r.columns for r in rules.RULES.values() if r.table == table)
            con.execute(f"create temp table {table} ({', '.join(f'{c.name} {_type(c.kind)}' for c in columns)})")
    year = as_of.year - (as_of.month <= 2)
    weights = formula["internship_weights"]
    try:
        cursor = con.execute(SQL, {
            "as_of": as_of, "home": home, "version": version, "has_industry": has_industry, "graduate_quarantined": graduate_quarantined, **formula["weighted_employment"],
            "days": [int(d) for d in weights], "weights": list(weights.values()),
            "departments": formula["internship_departments"].get(str(year), {}).get(univ, [])})
        names = [c[0] for c in cursor.description]
        return [dict(zip(names, r)) for r in cursor.fetchall()]
    finally:
        if not has_industry:
            for table in INDUSTRY:
                con.execute(f"drop table {table}")


def compare(rows, checked):
    """집계와 검산의 상태, 분자, 분모, 값이 모두 같은지 본다"""
    key, value = ("metric_code", "ref_year", "department_key", "segment"), ("status", "numerator", "denominator", "value")
    mine = {tuple(r[k] for k in key): tuple(r[v] for v in value) for r in rows if r["metric_code"] != "GRAD_QUARANTINED_COUNT"}      # 이 건수는 HAKSA의 실행 기록에서 온다
    if len(mine) + 1 != len(rows):
        raise Mismatch("같은 지표의 행이 둘 이상입니다")
    if wrong := sorted(k for k in mine.keys() | checked.keys() if mine.get(k) != checked.get(k)):
        raise Mismatch(f"지표 {len(wrong)}개가 검산과 다릅니다. 처음 몇 개: {', '.join('/'.join(map(str, k)) for k in wrong[:5])}")


def _rows(con):
    """검산에 넘길 {표: 행 목록}. 없는 표는 None"""
    found = {}
    for table in TABLES:
        cursor = con.execute(f"from {table}") if _exists(con, table) else None
        found[table] = cursor and [dict(zip([c[0] for c in cursor.description], r)) for r in cursor.fetchall()]
    return found


def _exists(con, table):
    return con.execute("select count(*) from duckdb_tables() where table_name = $1", [table]).fetchone()[0] > 0


def _type(kind):
    return kind if kind.startswith("decimal") else "boolean" if kind == "code:yn" else TYPES.get(kind, "varchar")
