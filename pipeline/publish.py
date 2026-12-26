"""승인된 결과를 서비스 DB에 게시한다 (데이터 설계서 11장). 비활성 슬롯에 모두 넣고 대조한 뒤 한 번에 전환한다.
접속 하나로 처음부터 끝까지 한다. 접속이 끊기면 게시 잠금도 풀리고, 커밋하지 않은 것은 남지 않는다."""
import logging
import secrets
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from datetime import timedelta

import duckdb
import psycopg
from psycopg.rows import dict_row

from . import metrics
from .gate import Mismatch
from .rules import ORDER, RULES, SOURCE_OF, folder
from .runner import DEPENDS, Clock, describe, stale
from .sources import midnight_after

log = logging.getLogger(__name__)
LOCK = 20262, 1                     # 게시 잠금의 번호
LOCK_WAIT = "5s"                    # 방금 죽은 게시의 접속을 DB가 정리할 시간
RESET_TRIES, RESET_WAIT = 15, 3     # 앱의 트랜잭션은 30초를 넘지 않으므로 그보다 오래 기다린다. 한 번에 2초씩 기다린 뒤 3초 쉰다
KEEP = timedelta(days=90)           # 지표와 실행 이력을 남기는 기간
PUBLISH = "PUBLISH"                 # 원천은 모두 승인됐는데 집계나 적재에서 실패함
# 서비스 DB의 표: (건수를 비교할 정제 영역의 행, 옮길 값). 뒤의 표가 앞의 표를 참조하므로 이 순서로 넣는다
GRADUATES = "student where status_code = 'GRADUATED'"
# 오늘의 학생 명단에 없는 학생의 실습은 지표처럼 뺀다. 산학협력만 어제 결과를 쓰는 날에 생길 수 있다
INTERNSHIPS = "internship where student_key in (select student_key from student)"
DETAIL = {
    "department": ("department", "select department_key, name, college from department"),
    "student": ("student", "select student_key, department_key, status_code, grade_level, admission_year, graduated_on from student"),
    "student_scope": ("student", f"""select student_key, status_code in ('GRADUATED', 'COMPLETED') or (status_code = 'ENROLLED' and coalesce(grade_level, 0) = 4) as career_scope,
                                       student_key in (select student_key from {INTERNSHIPS}) as project_scope from student"""),
    "professor": ("professor", "select professor_key, department_key from professor"),
    "advisor_assignment": ("advisor_assignment", "select student_key, professor_key, started_on, ended_on from advisor_assignment"),
    "student_pii": ("student", "select student_key, student_no, full_name, phone, email from pii"),
    "grade_record": ("grade", "select grade_id, student_key, c.name as course_name, year, term, credits, is_passed from grade g join course c on c.course_code = g.course_code"),
    "grade_score": ("grade", "select grade_id, student_key, raw_score, letter_grade from grade"),
    "lms_enrollment": ("lms_enrollment", """select enrollment_id, student_key, c.name as course_name, status_code, progress_pct, completed_at
                                            from lms_enrollment e join lms_course c on c.course_id = e.course_id"""),
    "employment": (GRADUATES, "select student_key, graduation_year as survey_year, outcome_code, company_name, work_sido_code, employed_on from graduate_outcome"),
    "company": ("company", "select company_key, name, sido_code, agreement_from, agreement_to from company"),
    "internship": (INTERNSHIPS, f"select internship_id, student_key, company_key, year, started_on, ended_on, status_code from {INTERNSHIPS}"),
    "program_participation": ("program_participation", """select participation_id, student_key, p.name as program_name, p.year, status_code
                                                          from program_participation a join program p on p.program_id = a.program_id"""),
}
REFINED = {**{rule.table: SOURCE_OF[name] for name, rule in RULES.items()}, "graduate_outcome": "EMPLOYMENT"}
HISTORY = ("run_id", "university_id", "source_code", "as_of_date", "status", "read_count", "valid_count", "quarantined_count", "reread_count", "started_at", "ended_at", "error_code", "quarantine_listed")
YEARS = ("run_id", "university_id", "survey_year", "read_count", "valid_count", "quarantined_count", "reread_count")
QUARANTINE = ("run_id", "university_id", "source_table", "raw_run_id", "row_no", "source_record_id", "column_name", "reason_code", "is_derived")


class PublishRefused(ValueError):
    """게시를 시작하지 않음. 서비스 DB의 게시 결과는 바뀌지 않는다"""


class PublishFailed(RuntimeError):
    """도중에 멈춤. 옛 결과가 그대로 보인다. 커밋하는 순간에 접속이 끊겼다면 새 결과일 수도 있다. 문구에 원래 값을 넣지 않는다"""


@dataclass
class Plan:
    """대학 하나의 게시"""
    univ: object
    runs: dict                  # {원천: 게시할 실행}
    failed: list                # 실패한 원천. 비어 있으면 새 기준일로 게시한다
    history: list               # 최근의 실행 기록
    metrics: list = field(default_factory=list)
    quarantine: list = field(default_factory=list)
    listed: set = field(default_factory=set)    # 이번에 격리 목록을 올릴 실행

    def fail(self, e):
        log.error("게시 실패 %s: %s", self.univ.code, e if isinstance(e, Mismatch) else describe(e))       # 다른 예외의 문구에는 원래 값이 있을 수 있다
        self.failed.append(PUBLISH)


def choose(ops, university_id, day):
    """({원천: 게시할 실행}, [실패한 원천]). 앞 원천이 실패해 시작하지 못한 원천은 실패로 적지 않는다.
    산학협력은 그날 것이 거부돼도 게시를 막지 않고, 마지막으로 승인된 결과를 쓴다. 재처리가 끝나지 않았으면 옛 규칙의 결과이므로 막는다"""
    broken = {source for d, source in stale(ops, university_id) if d <= day}        # 재처리가 끝나지 않아 옛 결과가 섞여 있다
    runs, failed = {}, []
    for source, parents in DEPENDS.items():
        if source == "INDUSTRY" or any(p not in runs for p in parents):
            continue
        run = ops.last(university_id, source, day)
        # 앞 원천보다 먼저 실행된 결과는 옛 학생 명단으로 검사한 것이다
        if run and run["status"] == "ACCEPTED" and source not in broken and all(run["seq"] > runs[p]["seq"] for p in parents):
            runs[source] = run
        else:
            failed.append(source)
    if "INDUSTRY" in broken and all(p in runs for p in DEPENDS["INDUSTRY"]):
        failed.append("INDUSTRY")
    elif industry := ops.accepted(university_id, "INDUSTRY", before=day + timedelta(days=1)):
        runs["INDUSTRY"] = industry
    return runs, failed


class Publisher:
    def __init__(self, login, ops, univs, aggregate, detail, lake="s3://{}/".format, clock=None):
        """login: publisher 계정의 접속 정보. aggregate, detail: 저장소를 읽는 DuckDB 연결. 집계는 lake-refined만 읽는 키로 연다.
        lake(버킷): 폴더 앞에 붙일 주소"""
        self.login, self.ops, self.univs, self.aggregate, self.detail, self.lake, self.clock = login, ops, univs, aggregate, detail, lake, clock or Clock()

    def publish(self, day):
        """{대학 코드: [실패한 원천]}. 빈 목록이면 새 기준일로 게시됐고, 아니면 직전 게시를 유지한다"""
        if self.clock.now() < midnight_after(day):
            raise PublishRefused("기준일이 아직 끝나지 않아 게시할 수 없습니다")
        try:
            if not any(self.ops.last(u.id, "HAKSA", day) for u in self.univs):      # 학사는 언제나 처음 실행한다
                raise PublishRefused(f"{day}에 수집한 기록이 없습니다")
            return self._publish(day)
        except PublishRefused:
            raise
        except Exception as e:
            raise PublishFailed(describe(e)) from None

    def _publish(self, day):
        with psycopg.connect(**self.login, autocommit=True, row_factory=dict_row) as con:
            self.lock(con)
            self.check_order(con, day)
            plans = [self.plan(univ, day, self.listed(con, univ)) for univ in self.univs]
            target = None
            if any(not p.failed for p in plans):
                target = self.reset(con)
                for p in plans:
                    if not p.failed:
                        self.try_load(con, p, target)
            self.complete(con, plans, day, None if all(p.failed for p in plans) else target)
            return {p.univ.code: p.failed for p in plans}

    # ── 준비 ───────────────────────────────────────────────
    def lock(self, con):
        """게시는 한 번에 하나만 한다. 접속이 끊기면 DB가 푼다"""
        try:
            con.execute("select set_config('lock_timeout', %s, false)", (LOCK_WAIT,))
            con.execute("select pg_advisory_lock(%s, %s)", LOCK)
        except psycopg.errors.LockNotAvailable:
            raise PublishRefused("다른 게시가 실행 중입니다. 끝난 뒤 다시 실행하세요") from None

    def check_order(self, con, day):
        for univ in self.univs:
            with self.context(con, univ):
                last = con.execute("select last_attempt_as_of from svc.published_university").fetchone()
            if last and last["last_attempt_as_of"] > day:
                raise PublishRefused(f"이미 {last['last_attempt_as_of']}까지 게시해 {day}로 되돌릴 수 없습니다")

    def listed(self, con, univ):
        with self.context(con, univ):
            return {r["run_id"] for r in con.execute("select run_id from svc.pipeline_run where quarantine_listed")}

    def plan(self, univ, day, listed):
        """게시할 실행을 정하고 지표를 계산한다. 실행마다 폴더가 달라 정한 뒤에는 수집이 다시 시작돼도 결과가 바뀌지 않는다"""
        with self.ops.university(univ.id, alone=True) as held:
            if not held:
                raise PublishRefused(f"{univ.name}의 수집이나 재처리가 실행 중입니다. 끝난 뒤 다시 실행하세요")
            plan = Plan(univ, *choose(self.ops, univ.id, day), self.ops.history(univ.id, day - KEEP, day))
        try:
            self.quarantine(plan, day, listed)
            if not plan.failed:
                metrics.load(self.aggregate, self.lake("lake-refined"), univ.code, plan.runs)
                plan.metrics = metrics.public(self.aggregate, univ.code, day, plan.runs["HAKSA"]["graduate_quarantined"])
        except Exception as e:
            plan.fail(e)
        return plan

    def quarantine(self, plan, day, listed):
        """기준일과 원천마다 마지막으로 검증한 실행과 게시할 실행의 격리 목록. 이미 올린 것(listed)은 뺀다. 원래 값(raw)은 읽지 않는다"""
        checked, used = {(r["as_of"], r["source"]): r["run_id"] for r in plan.history if r["read_count"] is not None}, {r["run_id"] for r in plan.runs.values()}
        for run in (r for r in plan.history if r["run_id"] in (used | set(checked.values())) - listed):
            try:
                rows = self.quarantined(plan, run)
            except duckdb.Error as e:
                if run["as_of"] == day or run["run_id"] in used:
                    raise
                # 지난 기준일의 목록 때문에 새 게시를 막지 않는다. 다음에 게시할 때 다시 읽는다
                log.warning("%s %s %s의 격리 목록을 읽지 못했습니다: %s", plan.univ.code, run["as_of"], run["source"], describe(e))
                continue
            plan.quarantine += rows
            plan.listed.add(run["run_id"])

    def quarantined(self, plan, run):
        rows = []
        for table in ORDER[run["source"]]:
            path = f"{self.lake('lake-quarantine')}{folder(run['source'] + '/' + table, plan.univ.code, run)}/*.parquet"
            found = self.detail.execute("""select run_id, row_no, source_record_id, column_name, reason_code, is_derived
                                           from read_parquet($1, hive_partitioning = false)""", [path]).fetchall()
            rows += [(run["run_id"], plan.univ.id, table, *r) for r in found]
        return rows

    # ── 비활성 슬롯에 넣기 ─────────────────────────────────────
    def reset(self, con):
        """비활성 슬롯을 비우고 이름을 돌려준다. 조회가 쓰고 있으면 끝나기를 기다린다"""
        for left in reversed(range(RESET_TRIES)):
            try:
                return con.execute("select svc.reset_inactive_slot() slot").fetchone()["slot"]
            except psycopg.errors.LockNotAvailable:
                if not left:
                    raise PublishRefused("조회가 끝나지 않아 슬롯을 비우지 못했습니다. 잠시 뒤 다시 실행하세요") from None
                self.clock.sleep(RESET_WAIT)
            except psycopg.errors.RaiseException as e:      # 전환한 지 60초가 지나지 않음
                raise PublishRefused(e.diag.message_primary) from None

    def try_load(self, con, plan, target):
        try:
            self.load(con, plan, target)
        except Exception as e:
            if con.closed:
                raise
            plan.fail(e)            # 트랜잭션 하나로 넣었으므로 이 대학의 행은 남지 않는다

    def load(self, con, plan, target):
        """성공한 대학 하나의 상세 데이터. 대조가 하나라도 맞지 않으면 모두 취소된다"""
        code, runs, refined = plan.univ.code, plan.runs, self.lake("lake-refined")
        metrics.load(self.detail, refined, code, runs, REFINED)
        if "INDUSTRY" not in runs:
            metrics.empty(self.detail, metrics.INDUSTRY)
        self.detail.execute("create or replace temp table pii as from read_parquet($1, hive_partitioning = false)",
                            [f"{self.lake('lake-pii')}{folder('student', code, runs['HAKSA'])}/*.parquet"])
        for source, run in runs.items():        # 저장소의 파일이 빠지거나 잘리지 않았는지
            for name, c in self.ops.counts(run["run_id"]).items():
                if (found := self.rows(RULES[name].table)) != c["valid"]:
                    raise Mismatch(f"{name}: 승인할 때 {c['valid']}행, 정제 영역 {found}행")
        with self.context(con, plan.univ):
            for table, (rows, query) in DETAIL.items():
                self.insert(con, table, query, plan.univ, target)
                self.same(table, self.rows(rows), self.count(con, table, plan.univ, target))

    def insert(self, con, table, query, univ, target):
        """RLS가 있는 표에는 직접 COPY할 수 없어 임시 테이블을 거친다"""
        cursor = self.detail.execute(query)
        columns = ", ".join(c[0] for c in cursor.description)
        con.execute(f"create temp table stage as select {columns} from svc.{table} with no data")
        with con.cursor().copy(f"copy stage ({columns}) from stdin") as copy:
            while rows := cursor.fetchmany(10_000):
                for row in rows:
                    copy.write_row(row)
        con.execute(f"insert into svc.{table} (slot, university_id, {columns}) select %s, %s, {columns} from stage", (target, univ.id))
        con.execute("drop table stage")

    def carry(self, con, univ, target):
        """실패한 대학의 직전 데이터를 활성 슬롯에서 옮긴다. 게시된 적이 없으면 옮길 것이 없다"""
        with self.context(con, univ):
            active = con.execute("select active_slot from svc.published_state").fetchone()["active_slot"]
            for table in DETAIL:
                columns = ", ".join(c.name for c in con.execute(f"select * from svc.{table} limit 0").description if c.name != "slot")
                con.execute(f"insert into svc.{table} (slot, {columns}) select %s, {columns} from svc.{table} where slot = %s and university_id = %s", (target, active, univ.id))
                self.same(table, self.count(con, table, univ, active), self.count(con, table, univ, target))

    def rows(self, rows):
        return self.detail.execute(f"select count(*) from {rows}").fetchone()[0]

    def count(self, con, table, univ, slot):
        return con.execute(f"select count(*) n from svc.{table} where slot = %s and university_id = %s", (slot, univ.id)).fetchone()["n"]

    @staticmethod
    def same(table, want, found):
        if want != found:
            raise Mismatch(f"{table}: 넣어야 할 {want}행, 비활성 슬롯 {found}행")

    # ── 전환 ───────────────────────────────────────────────
    def complete(self, con, plans, day, target):
        """target이 없으면 새로 게시할 대학이 없는 것이다. 상태와 이력만 바꾼다"""
        try:
            if target:
                for p in plans:
                    if p.failed:
                        self.carry(con, p.univ, target)
                con.execute("select svc.analyze_inactive_slot()")
            self.finish(con, plans, day, target)
        except Exception as e:
            # 전환하지 못했다. 옛 결과가 그대로 보이므로, 접속이 남아 있으면 갱신에 실패했다는 것은 알린다
            if not con.closed:
                for p in plans:
                    if not p.failed:
                        p.fail(e)
                    # 이력을 넣다가 실패한 것일 수 있으므로 상태를 먼저 따로 저장한다
                    for save in (lambda: self.save_state(con, p, day, None), lambda: self.save_history(con, p, day)):
                        with suppress(psycopg.Error), self.context(con, p.univ):
                            save()
            raise

    def finish(self, con, plans, day, target):
        """지표, 대학별 상태, 실행 이력, 슬롯을 한 트랜잭션에서 바꾼다. target이 없으면 슬롯은 그대로 둔다"""
        with con.transaction():
            for p in plans:
                with self.context(con, p.univ):
                    self.save_history(con, p, day)
                    self.save_state(con, p, day, None if p.failed else self.save_release(con, p, day))
            if target:
                self.switch(con, target)
            con.execute("select svc.purge_logs()")

    def switch(self, con, target):
        con.execute("select svc.switch_active_slot(%s)", (target,))

    def save_release(self, con, plan, day):
        release, industry = f"{plan.univ.code}-{day:%Y%m%d}-{secrets.token_hex(4)}", plan.runs.get("INDUSTRY")
        con.execute("insert into svc.release (release_id, university_id, as_of_date, run_ids, industry_received_at) values (%s, %s, %s, %s, %s)",
                    (release, plan.univ.id, day, [r["run_id"] for r in plan.runs.values()], industry and industry["file_received_at"]))
        _insert(con, "metric_value", ("release_id", "university_id", *plan.metrics[0]), [(release, plan.univ.id, *r.values()) for r in plan.metrics])
        return release

    def save_state(self, con, plan, day, release):
        """새 게시가 없으면 화면에 보이는 게시(release_id)는 그대로 두고 마지막 시도만 바꾼다"""
        con.execute("""insert into svc.published_university (university_id, release_id, last_attempt_as_of, last_attempt_status, last_failed_sources) values (%s, %s, %s, %s, %s)
                       on conflict (university_id) do update set release_id = coalesce(excluded.release_id, published_university.release_id), last_attempt_as_of = excluded.last_attempt_as_of,
                         last_attempt_status = excluded.last_attempt_status, last_failed_sources = excluded.last_failed_sources, last_attempt_at = now()""",
                    (plan.univ.id, release, day, "FAILED" if plan.failed else "SUCCEEDED", plan.failed))
        # 같은 기준일의 옛 게시, 90일이 지난 게시를 지운다. 달마다 마지막 게시는 남긴다
        con.execute("""delete from svc.release r where release_id <> (select p.release_id from svc.published_university p)
                       and (as_of_date = %s and %s or as_of_date <= %s and exists (select 1 from svc.release n
                            where date_trunc('month', n.as_of_date) = date_trunc('month', r.as_of_date) and n.as_of_date > r.as_of_date))""", (day, release is not None, day - KEEP))

    def save_history(self, con, plan, day):
        rows = [(r["run_id"], plan.univ.id, r["source"], r["as_of"], r["status"], r["read_count"], r["loaded_count"], r["quarantined_count"], r["reread_count"],
                 r["started_at"], r["finished_at"], r["failure"], r["run_id"] in plan.listed) for r in plan.history]
        # 중단된 실행은 나중에 승인될 수 있다. 격리 목록은 나중에 올릴 수 있다
        _insert(con, "pipeline_run", HISTORY, rows, "on conflict (run_id) do update set status = excluded.status, quarantine_listed = pipeline_run.quarantine_listed or excluded.quarantine_listed")
        years = [(r["run_id"], plan.univ.id, y["survey_year"], y["read"], y["loaded"], y["cause"] + y["derived"], y["reread"]) for r in plan.history for y in r["years"]]
        _insert(con, "pipeline_year_count", YEARS, years, "on conflict do nothing")
        _insert(con, "quarantine_item", QUARANTINE, plan.quarantine, "on conflict do nothing")
        con.execute("delete from svc.pipeline_run where as_of_date <= %s", (day - KEEP,))

    @contextmanager
    def context(self, con, univ):
        """그 대학의 행만 읽고 쓸 수 있는 트랜잭션"""
        with con.transaction():
            con.execute("select set_config('app.university_id', %s, true)", (str(univ.id),))
            yield


def _insert(con, table, columns, rows, more=""):
    con.cursor().executemany(f"insert into svc.{table} ({', '.join(columns)}) values ({', '.join(['%s'] * len(columns))}) {more}", rows)
