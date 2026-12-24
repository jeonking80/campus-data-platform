"""정제한 표에서 지표를 계산하고 독립 검산과 비교한 뒤 소수 집단을 숨긴다 (지표 정의서). 다른 모듈은 public으로만 값을 얻는다.
이름이 밑줄로 시작하는 함수의 결과는 소수 집단 비공개를 적용하기 전의 값이라 어디에도 저장하거나 출력하지 않는다. 오류 문구에도 인원을 적지 않는다."""
import re
import tomllib
from pathlib import Path

from . import rules
from .audit import audit
from .audit_hidden import hidden as audit_hidden
from .gate import Mismatch

HERE = Path(__file__).parent
# 주석에 적은 $를 매개변수로 읽지 않도록 주석을 지운다
FACTS, METRICS, HIDDEN = (re.sub(r"--.*", "", (HERE / f"{n}.sql").read_text(encoding="utf-8")) for n in ("facts", "metrics", "hidden"))
KEY = ("metric_code", "ref_year", "department_key", "segment")
# 지표에 쓰는 정제 테이블: 원천. graduate_outcome은 취업 등록을 정제할 때 만든다
TABLES = {"department": "HAKSA", "student": "HAKSA", "lms_enrollment": "LMS_ENROLL", "program": "LMS", "program_participation": "LMS_ENROLL",
          "employment": "EMPLOYMENT", "graduate_outcome": "EMPLOYMENT", "company": "INDUSTRY", "company_activity": "INDUSTRY", "internship": "INDUSTRY", "kpi_target": "INDUSTRY"}
INDUSTRY = [t for t, source in TABLES.items() if source == "INDUSTRY"]
QUARANTINED_GRADUATES = ("GRAD_QUARANTINED_COUNT", 0, "*", "*")        # HAKSA의 실행 기록에서 온 건수. 검산은 정제한 표만 보므로 따로 더해 비교한다
TYPES = {"student": "varchar", "text": "varchar", "company": "varchar", "internship": "varchar", "int": "bigint", "date": "date"}


def formulas(folder=HERE / "formulas"):
    """{산식 버전: 설정}"""
    return {int(p.stem): tomllib.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.toml"))}


def load(con, bucket, univ, runs, tables=TABLES):
    """정제한 표를 DuckDB의 메모리로 읽는다. bucket: 's3://lake-refined/'처럼 폴더 앞에 붙일 주소. runs: {원천: {as_of, run_id}}.
    승인된 산학협력 자료가 한 번도 없었으면 INDUSTRY를 뺀다"""
    for table, source in tables.items():
        if source in runs:
            # 경로의 as_of= 같은 이름이 열로 붙으면 안 된다
            con.execute(f"create or replace temp table {table} as select * from read_parquet($1, hive_partitioning = false)", [f"{bucket}{rules.folder(table, univ, runs[source])}/*.parquet"])
        else:
            con.execute(f"drop table if exists {table}")


def public(con, univ, as_of, graduate_quarantined, versions=None):
    """소수 집단을 숨긴, 게시해도 되는 지표의 행. 숨길 목록도 독립 검산과 하나라도 다르면 Mismatch"""
    home, tables, found = rules.load(univ)["sido"], _rows(con), []
    for version, formula in (formulas() if versions is None else versions).items():
        rows = _calculate(con, tables, univ, as_of, graduate_quarantined, version, formula)
        cells = {tuple(r.values()) for r in _run(con, univ, as_of, formula, FACTS + HIDDEN)}
        if wrong := sorted(cells ^ audit_hidden(tables, univ, home, as_of, formula) | cells - {tuple(r[k] for k in KEY) for r in rows}):
            raise Mismatch(f"숨길 지표 {len(wrong)}개가 검산과 다릅니다. 처음 몇 개: {_names(wrong)}")
        found += [{**r, "status": "SUPPRESSED", "numerator": None, "denominator": None, "value": None} if tuple(r[k] for k in KEY) in cells else r for r in rows]
    return found


def empty(con, tables):
    """산학협력 자료가 없는 대학에 넣는 빈 표"""
    for table in tables:
        columns = next(r.columns for r in rules.RULES.values() if r.table == table)
        con.execute(f"create temp table {table} ({', '.join(f'{c.name} {_type(c.kind)}' for c in columns)})")


def _calculate(con, tables, univ, as_of, graduate_quarantined, version, formula):
    """한 산식 버전의 모든 지표. 독립 검산과 하나라도 다르면 Mismatch. tables: _rows의 결과"""
    rows = _measure(con, univ, as_of, version, formula, graduate_quarantined)
    checked = audit(tables, univ, rules.load(univ)["sido"], as_of, formula)
    _compare(rows, {**checked, QUARANTINED_GRADUATES: ("OK", graduate_quarantined, None, graduate_quarantined)})
    return rows


def _measure(con, univ, as_of, version, formula, graduate_quarantined):
    rows = _run(con, univ, as_of, formula, FACTS + METRICS, version=version, graduate_quarantined=graduate_quarantined, **formula["weighted_employment"])
    for r in rows:      # 건수는 30.0이 아니라 30으로 둔다. 비율과 한 열이라 SQL에서는 형을 나눌 수 없다
        if r["status"] == "OK" and r["denominator"] is None:
            r["numerator"], r["value"] = int(r["numerator"]), int(r["value"])
    return rows


def _run(con, univ, as_of, formula, sql, **more):
    has_industry = _exists(con, "company")
    if not has_industry:
        empty(con, INDUSTRY)
    year = as_of.year - (as_of.month <= 2)
    weights = formula["internship_weights"]
    try:
        given = {"as_of": as_of, "home": rules.load(univ)["sido"], "has_industry": has_industry, "days": [int(d) for d in weights], "weights": list(weights.values()), **more,
                 "departments": formula.get("internship_departments", {}).get(str(year), {}).get(univ, [])}
        cursor = con.execute(sql, {n: given[n] for n in set(re.findall(r"\$([a-z_]+)", sql))})
        names = [c[0] for c in cursor.description]
        return [dict(zip(names, r)) for r in cursor.fetchall()]
    finally:
        if not has_industry:
            for table in INDUSTRY:
                con.execute(f"drop table {table}")


def _compare(rows, checked):
    """집계와 검산의 상태, 분자, 분모, 값이 모두 같은지 본다"""
    value = ("status", "numerator", "denominator", "value")
    mine = {tuple(r[k] for k in KEY): tuple(r[v] for v in value) for r in rows}
    if len(mine) != len(rows):
        raise Mismatch("같은 지표의 행이 둘 이상입니다")
    if wrong := sorted(k for k in mine.keys() | checked.keys() if mine.get(k) != checked.get(k)):
        raise Mismatch(f"지표 {len(wrong)}개가 검산과 다릅니다. 처음 몇 개: {_names(wrong)}")


def _names(keys):
    return ", ".join("/".join(map(str, k)) for k in keys[:5])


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
