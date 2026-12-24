"""지표 시험에 쓰는 작은 대학. 정제한 표와 같은 모양의 표를 DuckDB의 메모리에 만든다. 졸업자 판정은 참조 계산(metric_check.py)으로 한다"""
from datetime import date

import duckdb

from generator.truth import metric_check
from pipeline import metrics, rules

DAY = date(2026, 12, 23)
FEBRUARY = date(2026, 2, 20)            # 졸업연도 2026
OUTCOME = "student_key varchar, graduation_year integer, department_key varchar, outcome_code varchar, company_name varchar, work_sido_code varchar, employed_on date"


def raw(con, univ, as_of, quarantined=0, versions=None):
    """숨기기 전의 지표. 독립 검산과 하나라도 다르면 Mismatch"""
    tables = metrics._rows(con)
    return [r for v, f in (metrics.formulas() if versions is None else versions).items() for r in metrics._calculate(con, tables, univ, as_of, quarantined, v, f)]


class Campus:
    def __init__(self, univ="GAON", departments=("010", "050"), industry=True):
        self.univ, self.home, self.rows = univ, rules.load(univ)["sido"], {t: [] for t in metrics.TABLES}
        self.industry, self.broken = industry, set()
        for d in departments:
            self.add("department", department_key=d, name=f"학과 {d}", college="대학", admission_quota=50)

    def add(self, table, **row):
        row = {"record_id": len(self.rows[table]) + 1, **row}
        self.rows[table].append(row)
        return row

    # ── 행 만들기 ──
    def student(self, dept="010", status="ENROLLED", graduated_on=None, foreign=False):
        key = f"s{len(self.rows['student'])}"
        return self.add("student", student_key=key, department_key=dept, status_code=status, admission_year=2022, graduated_on=graduated_on, is_foreign=foreign)["student_key"]

    def graduate(self, outcome=None, sido=None, employed_on=None, dept="010", day=FEBRUARY, foreign=False):
        """outcome: 취업 등록의 표준 코드. None은 등록 없음, 'QUARANTINED'는 격리된 등록"""
        key, year = self.student(dept, "GRADUATED", day, foreign), metric_check.graduation_year(day)
        if outcome == "QUARANTINED":
            self.broken.add(key)
        elif outcome:
            self.add("employment", student_key=key, survey_year=year, outcome_code=outcome, work_sido_code=sido, employed_on=employed_on)
        return key

    def course(self, student, day=date(2026, 9, 1), status="COMPLETED", progress=100):
        self.add("lms_enrollment", enrollment_id=len(self.rows["lms_enrollment"]), student_key=student, course_id=1, enrolled_on=day, status_code=status, progress_pct=progress)

    def program(self, student, year=2026, status="COMPLETED"):
        if not any(p["program_id"] == year for p in self.rows["program"]):
            self.add("program", program_id=year, name=f"{year} 특강", year=year)
        self.add("program_participation", participation_id=len(self.rows["program_participation"]), student_key=student, program_id=year, status_code=status)

    def company(self, start=date(2024, 1, 1), end=None):
        return self.add("company", company_key=f"C{len(self.rows['company'])}", name="기업", agreement_from=start, agreement_to=end)["company_key"]

    def activity(self, company, day):
        self.add("company_activity", company_key=company, held_on=day, activity_type="기술자문")

    def intern(self, student, start=date(2026, 7, 1), days=84, status="COMPLETED", standard=True, company=None):
        company = company or (self.rows["company"][0]["company_key"] if self.rows["company"] else self.company())
        self.add("internship", internship_id=f"I{len(self.rows['internship'])}", student_key=student, company_key=company, year=metric_check.academic_year(start),
                 started_on=start, ended_on=date.fromordinal(start.toordinal() + days - 1), status_code=status, is_standard=standard)

    def target(self, metric, value, version=1, year=2026, base=None):
        self.add("kpi_target", year=year, metric_code=metric, formula_version=version, target_value=value, base_year=None if base is None else 2023, base_value=base)

    # ── 계산 ──
    def outcomes(self, as_of):
        jobs = {(r["student_key"], r["survey_year"]): r for r in self.rows["employment"]}
        for s in self.rows["student"]:
            if s["status_code"] != "GRADUATED":
                continue
            year = metric_check.graduation_year(s["graduated_on"])
            job = jobs.get((s["student_key"], year), {})
            code = metric_check.outcome(s["is_foreign"], "QUARANTINED" if s["student_key"] in self.broken else job.get("outcome_code"), job.get("employed_on"),
                                        min(date(year, 12, 31), as_of))
            yield {"student_key": s["student_key"], "graduation_year": year, "department_key": s["department_key"], "outcome_code": code,
                   "work_sido_code": job.get("work_sido_code") if code.startswith("EMP_") else None}

    def connect(self, as_of=DAY):
        con = duckdb.connect()
        rows = {**self.rows, "graduate_outcome": list(self.outcomes(as_of))}
        for table, source in metrics.TABLES.items():
            if source == "INDUSTRY" and not self.industry:
                continue
            columns = [(c.name, metrics._type(c.kind)) for r in rules.RULES.values() if r.table == table for c in r.columns if not c.pii] or [c.split() for c in OUTCOME.split(", ")]
            con.execute(f"create temp table {table} ({', '.join(f'{n} {t}' for n, t in columns)})")
            if rows[table]:
                # 한 줄씩 넣으면 무작위 시험이 몇 배 느리다
                con.execute(f"insert into {table} select {', '.join(f'unnest(?::{t}[])' for _, t in columns)}", [[r.get(n) for r in rows[table]] for n, _ in columns])
        return con

    def metrics(self, as_of=DAY, quarantined=0, versions=None):
        rows = raw(self.connect(as_of), self.univ, as_of, quarantined, versions)
        return Values({(r["formula_version"], r["metric_code"], r["ref_year"], r["department_key"], r["segment"]): r for r in rows})


class Values(dict):
    def row(self, code, year=2026, dept="*", segment="*", version=1):
        return self[version, code, year, dept, segment]

    def __call__(self, *args, **kwargs):
        """(분자, 분모, 값). 계산 불가이면 상태"""
        r = self.row(*args, **kwargs)
        return tuple(None if r[n] is None else float(r[n]) for n in ("numerator", "denominator", "value")) if r["status"] == "OK" else r["status"]
