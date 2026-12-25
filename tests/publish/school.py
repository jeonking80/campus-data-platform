"""게시 시험의 준비. 서비스 DB와 운영 DB는 실제 PostgreSQL, 정제한 결과는 임시 폴더의 Parquet 파일이다.
로컬에서는 service-db 컨테이너에, CI에서는 TEST_PG_PASSWORD로 지정한 DB에 시험용 데이터베이스를 만들고 끝나면 지운다."""
import json
import os
import secrets
import signal
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta

import duckdb
import psycopg
import pytest
from psycopg.rows import dict_row

from campus import OUTCOME, Campus
from harness import admin_login
from pipeline import metrics, ops, rules, service_db, settings
from pipeline.gate import YEAR_COUNTS
from pipeline.publish import DETAIL, Publisher
from pipeline.runner import DEPENDS, Clock
from pipeline.sources import KST, midnight_after

DAYS = [date(2026, 12, d) for d in range(19, 24)]
UNIVS = settings.universities()
BAD = "run_id varchar, row_no bigint, origin varchar, row_key varchar, source_record_id varchar, column_name varchar, reason_code varchar, is_derived boolean, other_reasons varchar[], raw varchar"


class School(Campus):
    """대학 하나. save를 부를 때마다 지금의 내용을 새 실행의 결과로 저장한다"""
    def __init__(self, world, code):
        super().__init__(code)
        self.world, self.id, self.pii, self.bad = world, UNIVS[code].id, [], {}
        for table in {r.table for r in rules.RULES.values()} - set(self.rows):
            self.rows[table] = []

    def student(self, dept="010", status="ENROLLED", graduated_on=None, foreign=False, grade=2):
        key, n = str(uuid.uuid5(uuid.NAMESPACE_OID, f"{self.univ}{len(self.pii)}")), len(self.pii)
        self.add("student", student_key=key, department_key=dept, status_code=status, admission_year=2022, graduated_on=graduated_on, is_foreign=foreign,
                 grade_level=None if status in ("GRADUATED", "COMPLETED") else grade)
        self.pii.append({"student_key": key, "student_no": f"NO-{self.univ}-{n:05}", "full_name": f"이름{self.univ}{n}", "phone": None, "email": None})
        return key

    def fill(self, graduates=30, enrolled=30):
        """모든 표에 행이 있는 대학. 050 학과의 취업자는 3명이라 숨겨진다"""
        professor = self.add("professor", professor_key=str(uuid.uuid5(uuid.NAMESPACE_OID, f"{self.univ}P")), department_key="010", is_active=True)["professor_key"]
        self.add("course", course_code="C1", name="자료구조", credits=3)
        self.add("lms_course", course_id=1, name="연구윤리")
        people = [self.graduate("EMP_HEALTH_INS" if i % 3 else None, self.home, date(2026, 3, 2)) for i in range(graduates - 4)]
        people += [self.graduate("EMP_HEALTH_INS" if i else "QUARANTINED", self.home, date(2026, 3, 2), dept="050") for i in range(4)]
        people += [self.student(grade=1 + i % 4) for i in range(enrolled)]
        for i, p in enumerate(people):
            self.add("grade", grade_id=i, student_key=p, course_code="C1", year=2025, term="1", raw_score=90 - i % 40, letter_grade="F" if i % 10 == 0 else "A0", is_passed=i % 10 != 0)
            self.course(p)
            self.program(p)
            if i % 5 == 0:
                self.intern(p)
            if i >= graduates:
                self.add("advisor_assignment", student_key=p, professor_key=professor, started_on=date(2025, 3, 1))
        return self

    def tables(self, day):
        """{(원천, 버킷, 폴더 이름): (열 정의, 행)}"""
        found = {}
        for name, rule in rules.RULES.items():
            source = rules.SOURCE_OF[name]
            columns = [f"{c.name} {metrics._type(c.kind)}" for c in rule.columns if not c.pii] + ["is_passed boolean"] * (name == "GRADE")
            columns = [c.replace(" varchar", " timestamptz") if c.split()[0] in ("updated_at", "completed_at") else c for c in columns]
            found[source, "lake-refined", rule.table] = columns, self.rows[rule.table]
            found[source, "lake-quarantine", f"{source}/{name}"] = BAD.split(", "), self.bad.get(name, [])
        found["EMPLOYMENT", "lake-refined", "graduate_outcome"] = OUTCOME.split(", "), list(self.outcomes(day))
        found["HAKSA", "lake-pii", "student"] = [f"{c} varchar" for c in ("student_key", "student_no", "full_name", "phone", "email")], self.pii
        return found

    def save(self, day, *sources, status="ACCEPTED", hour=5, **values):
        """다음 날 hour시에 원천마다 실행 하나. sources가 없으면 모든 원천. {원천: 실행 번호}"""
        records, now, runs = self.world.ops, midnight_after(day) + timedelta(hours=hour), {}
        for source in sources or DEPENDS:
            with records.lock(self.id, source) as lock:
                runs[source] = run = records.start(lock, self.id, source, day, now, records.accepted(self.id, source, before=day), file_received_at=midnight_after(day) - timedelta(hours=4))
                if status in ("FAILED", "RUNNING"):
                    if status == "FAILED":
                        records.update(run, status=status, failure="SOURCE_UNAVAILABLE", finished_at=now)
                    continue
                counts = {}
                for (s, bucket, name), (columns, rows) in self.tables(day).items():
                    if s == source:
                        self.world.write(bucket, rules.folder(name, self.univ, {"as_of": day, "run_id": run}), columns, [{"run_id": run, **r} for r in rows])
                for table in rules.ORDER[source]:
                    good, bad = len(self.rows[rules.RULES[table].table]), len(self.bad.get(table, []))
                    counts[table] = {**dict.fromkeys((*ops.COUNTS,), 0), "read": good + bad, "loaded": good, "cause": bad, "valid": good, "new_valid": good,
                                     "quarantined": bad, "new_quarantined": bad, "quarantine_digest": "0"}
                if source == "EMPLOYMENT":      # 유효한 행은 모두 올해, 격리된 행은 연도를 알 수 없는 것으로 본다
                    c, zero = counts["EMPLOYMENT"], dict.fromkeys(YEAR_COUNTS, 0)
                    c["years"] = [{**zero, "survey_year": 2026, "read": c["loaded"], "loaded": c["loaded"]}] + [{**zero, "survey_year": None, "read": c["cause"], "cause": c["cause"]}] * (c["cause"] > 0)
                records.save_result(run, counts, collected_at=now, graduate_quarantined=0 if source == "HAKSA" else None, blocked_reason="기준 초과" if status == "BLOCKED" else None)
                records.update(run, status=status, finished_at=now, **values)
        return runs


class World:
    def __init__(self, admin, name, ops_login, root):
        self.admin, self.name, self.root, self.ops = {**admin, "dbname": name}, name, root, ops.Ops(ops_login)
        self.writer = duckdb.connect()
        self.schools = {c: School(self, c).fill() for c in UNIVS}

    def write(self, bucket, folder, columns, rows):
        path = self.root / bucket / folder
        path.mkdir(parents=True)
        con = self.writer
        con.execute(f"create or replace table t ({', '.join(columns)})")
        if rows:
            names = [c.split()[0] for c in columns]
            con.execute(f"insert into t select {', '.join(f'unnest(?::{c.split()[1]}[])' for c in columns)}", [[r.get(n) for r in rows] for n in names])
        con.execute(f"copy t to '{path}/part-0.parquet'")

    def save(self, day, **failures):
        """모든 대학의 하루. failures: 대학=실패한 원천. 실패한 원천을 참조하는 원천은 시작하지 않는다"""
        for code, school in self.schools.items():
            failed = failures.get(code)
            stopped = {s for s, parents in DEPENDS.items() if failed and (s == failed or failed in parents or failed == "HAKSA")}
            if good := [s for s in DEPENDS if s not in stopped]:
                school.save(day, *good)
            if failed:
                school.save(day, failed, status="FAILED")

    def grow(self):
        """다음 날이 되어 두 대학의 모든 상세 표에 행이 늘어난다"""
        for school in self.schools.values():
            p = school.graduate("EMP_HEALTH_INS", "KR-11", date(2026, 3, 2))
            n = len(school.rows["grade"])
            school.add("grade", grade_id=n, student_key=p, course_code="C1", year=2025, term="1", raw_score=80, letter_grade="B0", is_passed=True)
            school.course(p)
            school.program(p)
            school.intern(p, company=school.company())
            school.add("department", department_key=f"9{len(school.rows['department'])}", name="새 학과", college="대학")

    def publisher(self, day, kind=Publisher, **more):
        login = {**self.admin, "options": "-c role=publisher"}
        return kind(login, self.ops, UNIVS.values(), duckdb.connect(), duckdb.connect(), f"{self.root}/{{}}/".format,
                    Clock(now=lambda: datetime.combine(day + timedelta(days=1), datetime.min.time(), KST) + timedelta(hours=6), sleep=lambda s: None), **more)

    def publish(self, day, **more):
        return self.publisher(day, **more).publish(day)

    # ── 결과 보기 ──
    def sql(self, query, params=()):
        """RLS를 거치지 않고 읽는다"""
        with psycopg.connect(**self.admin, autocommit=True, row_factory=dict_row) as con:
            cursor = con.execute(query, params)
            return cursor.fetchall() if cursor.description else []

    @property
    def active(self):
        return self.sql("select active_slot from svc.published_state")[0]["active_slot"]

    def counts(self, code, slot=None):
        return {t: self.sql(f"select count(*) n from svc.{t} where slot = %s and university_id = %s", (slot or self.active, UNIVS[code].id))[0]["n"] for t in DETAIL}

    def screen(self, code):
        """화면에 보일 상태: (게시된 기준일, 마지막 시도, 실패한 원천)"""
        with psycopg.connect(**self.admin, options="-c role=app_user", row_factory=dict_row) as con:
            con.execute("select set_config('app.university_id', %s, true), set_config('app.role', 'CAREER_STAFF', true)", (str(UNIVS[code].id),))
            r = con.execute("select as_of_date, last_attempt_status, last_failed_sources from svc.published_university left join svc.release using (release_id)").fetchone()
        return r and (r["as_of_date"], r["last_attempt_status"], r["last_failed_sources"])

    def metrics(self, code):
        return self.sql("select m.* from svc.metric_value m join svc.published_university using (release_id) where m.university_id = %s order by 3, 4, 5, 6, 8", (UNIVS[code].id,))

    def snapshot(self):
        """화면에 보이는 모든 것. 슬롯이 있는 표는 활성 슬롯의 행"""
        found = {"active": self.active}
        for t in DETAIL:
            found[t] = sorted(json.dumps({**r, "slot": None}, default=str, sort_keys=True) for r in self.sql(f"select * from svc.{t} where slot = %s", (self.active,)))
        for t in ("release", "metric_value", "published_university", "pipeline_run", "pipeline_year_count", "quarantine_item"):
            found[t] = sorted(json.dumps(r, default=str, sort_keys=True) for r in self.sql(f"select * from svc.{t}"))
        return found


class Crashing(Publisher):
    """정한 시점에 프로세스를 죽이거나(kill) DB 접속을 끊는(cut) 게시"""
    def __init__(self, *args, stage, how, admin, **kwargs):
        super().__init__(*args, **kwargs)
        self.stage, self.how, self.admin, self.carrying = stage, how, admin, False

    def hit(self, stage):
        if stage != self.stage:
            return
        if self.how == "kill":
            os.kill(os.getpid(), signal.SIGKILL)
        with psycopg.connect(**self.admin, autocommit=True) as admin:
            admin.execute("select pg_terminate_backend(%s, 5000)", (self.con.info.backend_pid,))
        self.con.execute("select 1")

    def lock(self, con):
        self.con = con
        super().lock(con)
        self.hit("locked")

    def reset(self, con):
        target = super().reset(con)
        self.hit("reset")
        return target

    def insert(self, con, table, *args):
        super().insert(con, table, *args)
        if table == "grade_record":
            self.hit("insert")

    def carry(self, *args):
        self.carrying = True
        super().carry(*args)

    def same(self, table, want, found):
        super().same(table, want, found)
        if self.carrying and table == "grade_record":
            self.hit("carry")

    def finish(self, con, plans, day, target):
        if target:
            self.hit("analyzed")
        super().finish(con, plans, day, target)
        if target:
            self.hit("committed")

    def switch(self, con, target):
        super().switch(con, target)
        self.hit("uncommitted")


def crash(admin, name, ops_login, root, day, stage):
    """다른 프로세스에서 게시하다가 죽는다"""
    world = World.__new__(World)
    world.admin, world.root, world.ops = {**admin, "dbname": name}, root, ops.Ops(ops_login)
    world.publish(day, kind=Crashing, stage=stage, how="kill", admin=world.admin)


@contextmanager
def temporary():
    """시험용 데이터베이스 2개(서비스 DB, 운영 DB). 끝나면 지운다"""
    admin, name = admin_login(), f"test_{secrets.token_hex(4)}"
    ops_login = ops.prepare(admin, f"{name}_ops", secrets.token_hex(8))
    try:
        service_db.prepare(admin, name, {}, UNIVS.values())
        yield admin, name, ops_login
    finally:
        with psycopg.connect(**admin, autocommit=True) as con:
            for d in (name, f"{name}_ops"):
                con.execute(f"drop database if exists {d} with (force)")
            con.execute(f"drop role {name}_ops")


@pytest.fixture(scope="session")
def databases():
    with temporary() as made:
        yield made


@pytest.fixture
def world(databases, tmp_path):
    admin, name, ops_login = databases
    service_db.prepare(admin, name, {}, UNIVS.values(), reset=True)
    with psycopg.connect(**ops_login) as con:
        con.execute("truncate pipeline_run cascade")
    w = World(admin, name, ops_login, tmp_path)
    w.sql("update svc.published_state set min_gap = '0'")       # 60초 규칙은 test_pub32에서 따로 본다
    return w
