"""기획서의 시나리오 1, 2, 5를 처음부터 끝까지 실행한다 (S1-1 ~ S1-4, S2-1 ~ S2-3, PUB-01, PUB-03, KPI-01, KPI-06, KPI-08).
실제 원천에서 수집해 Glue로 정제하고 서비스 DB에 게시한다. 접근 키와 계정도 실제로 쓰는 것이다.
시나리오 5는 화면도 띄우므로 먼저 web 폴더에서 npm ci와 npm run build를 한다"""
import json
import os
import secrets
import shutil
import subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

import openpyxl
import psycopg
import pyarrow.parquet as pq
import pytest

from campus import raw as unhidden
from conftest import ENV, S3_PORT
from generator import load
from generator.__main__ import generate
from generator.timeline import DAYS, collected_at
from pipeline import lake, metrics, rules, service_db, settings
from pipeline.publish import DETAIL, Publisher
from pipeline.runner import Clock
from pipeline.sources import KST
from test_collect import drop_test_schemas, ops_db  # noqa: F401
from test_days import GOOD, UNIVS, School
from test_refine import filesystem, place  # noqa: F401

pytestmark = pytest.mark.local
THIS_YEAR = 2026


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    folder = tmp_path_factory.mktemp("data")
    generate(folder, ("CLEAN", "S1", "DAYS"))
    return folder


@pytest.fixture
def service():
    admin = settings.postgres(ENV, "SERVICE_PORT", 5434, dbname="postgres", user="postgres", password=ENV["SERVICE_ADMIN_PASSWORD"])
    name = f"test_{secrets.token_hex(4)}"
    service_db.prepare(admin, name, {"publisher": ENV["PUBLISHER_PASSWORD"], "app_user": ENV["APP_USER_PASSWORD"]}, settings.universities().values())
    yield {**admin, "dbname": name}
    with psycopg.connect(**admin, autocommit=True) as con:
        con.execute(f"drop database {name} with (force)")


@pytest.fixture
def stage(data, ops_db, admin, place, filesystem, tmp_path, service):  # noqa: F811
    s = Stage({u: School(u, data, ops_db, place, filesystem, tmp_path / u) for u in UNIVS}, service, ops_db, place)
    yield s
    for school in s.schools.values():
        school.engine.close()


class Stage:
    """두 대학과 서비스 DB"""
    def __init__(self, schools, service, ops, place):  # noqa: F811
        self.schools, self.service, self.ops, self.today = schools, service, ops, DAYS[0]
        aggregate, detail = (lake.connect(f"127.0.0.1:{S3_PORT}", ENV[f"S3_{n}_ACCESS_KEY"], ENV[f"S3_{n}_SECRET_KEY"]) for n in ("AGGREGATOR", "PUBLISHER"))
        self.login = {**service_db.publisher(ENV), "dbname": service["dbname"]}
        self.publisher = Publisher(self.login, ops, settings.universities().values(), aggregate, detail, f"s3://{{}}/{place}days/".format,
                                   Clock(now=lambda: collected_at(self.today).replace(tzinfo=KST)))
        self.sql("update svc.published_state set min_gap = '0'")         # 하루치가 60초 안에 끝난다

    def each(self, work):
        with ThreadPoolExecutor(2) as pool:
            return dict(zip(self.schools, pool.map(work, self.schools.values())))

    def publish(self, day):
        self.today = day
        return self.publisher.publish(day)

    def sql(self, query, *params):
        with psycopg.connect(**self.service) as con:
            cursor = con.execute(query, params)
            return cursor.fetchall() if cursor.description else []

    def counts(self, school):
        return {t: self.sql(f"select count(*) from svc.{t} where university_id = %s and slot = (select active_slot from svc.published_state)", school.univ.id)[0][0] for t in DETAIL}

    def shown(self, school):
        return self.sql("select as_of_date, last_attempt_status, last_failed_sources from svc.published_university join svc.release using (release_id) where release.university_id = %s", school.univ.id)[0]

    def app(self, school, role, query):
        """화면이 쓰는 계정으로 조회한다"""
        with psycopg.connect(**{**self.login, "user": "app_user", "password": ENV["APP_USER_PASSWORD"]}) as con:
            con.execute("select set_config('app.university_id', %s, true), set_config('app.role', %s, true)", (str(school.univ.id), role))
            return con.execute(query).fetchall()

    def values(self, school):
        """화면에 보이는 지표. 게시 번호는 뺀다"""
        return self.sql("select to_jsonb(m) - 'release_id' from svc.metric_value m join svc.published_university p using (release_id) where m.university_id = %s order by 1", school.univ.id)


def answer(school, day):
    """생성기가 만든 정답의 유효 행 수"""
    valid = {t: c["valid"] for t, c in school.answer["daily"][day.isoformat()].items()}
    graduates = school.table("lake-refined", "graduate_outcome", day, "EMPLOYMENT").num_rows
    return {"department": valid["DEPT"], **dict.fromkeys(("student", "student_scope", "student_pii"), valid["STUDENT"]), "professor": valid["PROFESSOR"],
            "advisor_assignment": valid["ADVISOR"], "grade_record": valid["GRADE"], "grade_score": valid["GRADE"], "lms_enrollment": valid["LMS_ENROLLMENT"],
            "employment": graduates, "company": valid["COMPANY"], "internship": valid["INTERNSHIP"], "program_participation": valid["PROGRAM_PARTICIPATION"]}


# ── 시나리오 1. 오류가 섞여도 취업률은 정확하다 ──────────────────────

def deliver(school, name, day):
    """원천을 이 세트로 바꾼다. 취업 파일의 안내 파일에는 보내는 날의 기준일을 적는다"""
    school.today, code = day, school.univ.code
    load.load(school.data.parent / name, code, ENV, inbox=school.inbox, name=school.name)
    shutil.copytree(school.inbox / school.name, school.inbox / code, dirs_exist_ok=True)
    manifest = school.inbox / code / "employment" / "manifest.json"
    manifest.write_text(json.dumps({**json.loads(manifest.read_text(encoding="utf-8")), "as_of": day.isoformat()}), encoding="utf-8")


def employment(school, day):
    """올해 조사연도의 (입력, 적재, {격리 사유: 행 수})"""
    # 재처리한 실행은 처음 수집한 원본을 쓴다
    run = school.ops.last(school.univ.id, "EMPLOYMENT", day)
    folder = rules.folder("EMPLOYMENT", school.univ.code, {"as_of": day.isoformat(), "run_id": run["raw_run_id"] or run["run_id"]})
    raw = pq.read_table(f"lake-raw/{school.prefix}{folder}/EMPLOYMENT.parquet", filesystem=school.fs).to_pylist()
    bad = [r for r in school.table("lake-quarantine", "EMPLOYMENT/EMPLOYMENT", day, "EMPLOYMENT").to_pylist() if json.loads(r["raw"])["survey_year"] == str(THIS_YEAR)]
    good = school.table("lake-refined", "employment", day, "EMPLOYMENT").to_pylist()
    return sum(r["survey_year"] == str(THIS_YEAR) for r in raw), sum(r["survey_year"] == THIS_YEAR for r in good), Counter(r["reason_code"] for r in bad)


def before_hiding(school, day):
    """숨기기 전의 모든 지표"""
    runs = {s: {"as_of": day.isoformat(), "run_id": r} for s, r in school.runs(day).items()}
    metrics.load(school.con, f"s3://lake-refined/{school.prefix}", school.univ.code, runs)
    return sorted(map(repr, unhidden(school.con, school.univ.code, day, school.ops.get(runs["HAKSA"]["run_id"])["graduate_quarantined"])))


def test_scenario_1(stage):
    """어제는 오류가 없었고, 오늘 취업 파일에 중복 3건과 없는 학번 2건이 섞여 들어온다"""
    yesterday, today = DAYS[-2:]
    stage.each(lambda s: deliver(s, "CLEAN", yesterday))
    assert stage.each(lambda s: s.runner.run_day(yesterday)) == {u: GOOD for u in UNIVS} and stage.publish(yesterday) == {u: [] for u in UNIVS}
    clean = stage.each(lambda s: (stage.counts(s), stage.values(s), before_hiding(s, yesterday)))
    assert {u: employment(s, yesterday) for u, s in stage.schools.items()} == {"GAON": (720, 720, {}), "NURI": (480, 480, {})}

    stage.each(lambda s: deliver(s, "S1", today))
    assert stage.each(lambda s: s.runner.run_day(today)) == {u: GOOD for u in UNIVS} and stage.publish(today) == {u: [] for u in UNIVS}
    # S1-1, S1-2: 입력 1,205 = 적재 1,200 + 격리 5
    want = {"GAON": (723, 720, {"DUPLICATE_EXACT": 2, "STUDENT_NOT_FOUND": 1}), "NURI": (482, 480, {"DUPLICATE_EXACT": 1, "STUDENT_NOT_FOUND": 1})}
    assert {u: employment(s, today) for u, s in stage.schools.items()} == want
    runs = stage.sql("select university_id, read_count, valid_count, quarantined_count, status from svc.pipeline_run where source_code = 'EMPLOYMENT' and as_of_date = %s order by 1", today)
    assert runs == [(1, 2163, 2160, 3, "ACCEPTED"), (2, 1442, 1440, 2, "ACCEPTED")]          # 이전 조사연도를 더한 건수
    # PUB-35: 화면이 쓰는 계정으로 조사연도별로 읽는다
    by_year = f"select survey_year, y.read_count, y.valid_count, y.quarantined_count, y.reread_count from svc.pipeline_year_count y join svc.pipeline_run r using (run_id) where as_of_date = '{today}' order by 1"
    assert {u: stage.app(s, "UNIV_ADMIN", by_year) for u, s in stage.schools.items()} == {
        u: [*((y, n, n, 0, 0) for y in (THIS_YEAR - 2, THIS_YEAR - 1)), (THIS_YEAR, n + bad, n, bad, 0)] for u, n, bad in (("GAON", 720, 3), ("NURI", 480, 2))}
    reasons = "select university_id, reason_code, count(*) from svc.quarantine_item join svc.pipeline_run using (run_id, university_id) where as_of_date = %s group by 1, 2 order by 1, 2"
    assert stage.sql(reasons, today) == [(1, "DUPLICATE_EXACT", 2), (1, "STUDENT_NOT_FOUND", 1), (2, "DUPLICATE_EXACT", 1), (2, "STUDENT_NOT_FOUND", 1)]
    # S1-3: 화면의 지표와 숨기기 전의 지표가 모두 어제와 같다
    assert stage.each(lambda s: (stage.counts(s), stage.values(s), before_hiding(s, today))) == clean
    assert all(stage.shown(s) == (today, "SUCCEEDED", []) and len(stage.values(s)) > 100 for s in stage.schools.values())

    # S1-4: 원천을 읽지 않고 저장된 원본으로 한 번 더
    before = stage.each(lambda s: (s.runs(today), s.hashes(today)))
    shown = stage.sql("select release_id from svc.published_university order by 1")
    for s in stage.schools.values():            # 원천을 읽으면 실패하도록 취업 파일을 없앤다
        (s.inbox / s.univ.code / "employment" / "employment.csv").unlink()
    assert stage.each(lambda s: s.runner.reprocess(today)) == {u: {today: GOOD} for u in UNIVS} and stage.publish(today) == {u: [] for u in UNIVS}
    after = stage.each(lambda s: (s.runs(today), s.hashes(today)))
    assert all(after[u][1] == before[u][1] and not set(after[u][0].values()) & set(before[u][0].values()) for u in UNIVS)
    assert {u: employment(s, today) for u, s in stage.schools.items()} == want
    assert stage.each(lambda s: (stage.counts(s), stage.values(s), before_hiding(s, today))) == clean
    assert not set(shown) & set(stage.sql("select release_id from svc.published_university"))
    assert stage.sql("select university_id, as_of_date from svc.release order by 1, 2") == [(n, d) for n in (1, 2) for d in (yesterday, today)]


# ── 시나리오 2. 수집이 실패하면 실패했다고 보인다 ──────────────────────

@contextmanager
def lms_stopped(school):
    """이 대학의 LMS만 접속할 수 없게 한다. 두 대학의 LMS가 로컬에서는 한 DB에 있어 계정의 로그인을 막는다"""
    account = load.reader(school.name).lower()
    with load.lms_admin(ENV) as con:
        con.execute(f"alter role {account} nologin")
    try:
        yield
    finally:
        with load.lms_admin(ENV) as con:
            con.execute(f"alter role {account} login")


def test_scenario_2(stage):
    first, yesterday, today = DAYS[:3]          # 마지막 날에 학생, 성적, 취업이 모두 늘어난다
    gaon, nuri = stage.schools.values()
    stage.each(School.start)
    assert stage.each(lambda s: s.runner.run_day(first)) == {u: GOOD for u in UNIVS}         # 처리만 하고 게시하지 않는다
    stage.each(lambda s: s.go_on(first, yesterday))
    assert stage.each(lambda s: s.runner.run_day(yesterday)) == {u: GOOD for u in UNIVS} and stage.publish(yesterday) == {u: [] for u in UNIVS}
    for s in stage.schools.values():            # PUB-01
        assert stage.counts(s) == answer(s, yesterday) and stage.shown(s) == (yesterday, "SUCCEEDED", []) and len(stage.values(s)) > 100
    # PUB-36: 게시하지 않고 지나간 첫날까지 격리 목록의 행 수가 격리 영역과 같다
    quarantined = [(day, sum(s.table("lake-quarantine", f"{source}/{t}", day, source).num_rows for s in stage.schools.values() for source, tables in rules.ORDER.items() for t in tables)) for day in (first, yesterday)]
    assert stage.sql("select as_of_date, count(*) from svc.quarantine_item join svc.pipeline_run using (run_id, university_id) group by 1 order by 1") == quarantined and all(n for _, n in quarantined)
    # 화면이 쓰는 계정으로도 읽힌다
    assert stage.app(gaon, "CAREER_STAFF", "select count(*) from svc.employment") == [(answer(gaon, yesterday)["employment"],)]

    # S2-1, S2-2, PUB-03: 누리대의 LMS만 멈춘 채 실행한다
    before = stage.counts(nuri), stage.values(nuri)
    stage.each(lambda s: s.go_on(yesterday, today))
    waited = []
    nuri.runner.clock.sleep = waited.append
    with lms_stopped(nuri):
        results = stage.each(lambda s: s.runner.run_day(today))
    assert results == {"GAON": GOOD, "NURI": {**GOOD, "LMS": "FAILED", "LMS_ENROLL": "NOT_STARTED"}} and len(waited) == 3
    assert stage.publish(today) == {"GAON": [], "NURI": ["LMS"]}
    assert stage.counts(gaon) == answer(gaon, today) != answer(gaon, yesterday) and stage.shown(gaon) == (today, "SUCCEEDED", [])
    assert (stage.counts(nuri), stage.values(nuri)) == before and stage.shown(nuri) == (yesterday, "FAILED", ["LMS"])
    status = "select as_of_date, last_attempt_as_of, last_attempt_status, last_failed_sources from svc.published_university join svc.release using (release_id, university_id)"
    seen = {s: (stage.app(s, "CAREER_STAFF", status), stage.app(s, "CAREER_STAFF", "select count(*) from svc.employment")) for s in (gaon, nuri)}
    assert seen == {gaon: ([(today, today, "SUCCEEDED", [])], [(answer(gaon, today)["employment"],)]), nuri: ([(yesterday, today, "FAILED", ["LMS"])], [(answer(nuri, yesterday)["employment"],)])}

    # S2-3: LMS를 복구하고 누리대의 오늘만 다시 실행한다. 이미 승인된 원천은 다시 읽지 않는다
    kept = stage.counts(gaon), stage.values(gaon), gaon.runs(today)
    others = {s: stage.ops.last(nuri.univ.id, s, today) for s in GOOD if s != "LMS_ENROLL"}         # LMS_ENROLL은 시작한 적이 없다
    assert nuri.runner.run_day(today) == GOOD and stage.publish(today) == {u: [] for u in UNIVS}
    assert {s for s, r in nuri.runs(today).items() if s not in others or r != others[s]["run_id"]} == {"LMS", "LMS_ENROLL"}
    assert stage.counts(nuri) == answer(nuri, today) != before[0] and stage.values(nuri) != before[1] and stage.shown(nuri) == (today, "SUCCEEDED", [])
    assert (stage.counts(gaon), stage.values(gaon), gaon.runs(today)) == kept and stage.shown(gaon) == (today, "SUCCEEDED", [])
    size(stage)


# ── 시나리오 5. 사업 목표 미달을 미리 안다 ──────────────────────

def browse(stage, school, step, **given):
    """시험용 DB를 읽는 화면을 띄우고 브라우저로 한 단계를 한다 (web/tests-scenario)"""
    login = stage.login
    env = {**os.environ, "DATABASE_URL": f"postgresql://app_user:{ENV['APP_USER_PASSWORD']}@{login['host']}:{login['port']}/{login['dbname']}", "SESSION_SECRET": secrets.token_hex(32),
           "DEMO_LOGIN": "1", "INDUSTRY_INBOX": str(school.inbox), "SCENARIO": json.dumps({"file": "", "day": "", "run": "", "read": 0, "valid": 0, "students": 0, **given})}
    done = subprocess.run(["npx", "playwright", "test", "-c", "scenario.config.ts", "-g", step], cwd=settings.ROOT / "web", env=env, capture_output=True, text=True, timeout=180)
    assert done.returncode == 0, done.stdout + done.stderr


def test_scenario_5(stage, tmp_path):
    """사업단 담당자가 화면에서 올린 엑셀에 없는 학번 1건과 중복 기업 1건이 섞여 있고, 현장실습 참여 학생의 목표가 실적보다 훨씬 높다"""
    yesterday, today = DAYS[-2:]
    gaon = stage.schools["GAON"]
    interns = """select numerator::int, target_value::int, achievement_level from svc.metric_progress m join svc.published_university using (release_id, university_id)
                 where university_id = 1 and metric_code = 'INTERN_STUDENTS' and ref_year = 2026 and department_key = '*' and segment = '*'"""
    stage.each(lambda s: deliver(s, "CLEAN", yesterday))
    assert stage.each(lambda s: s.runner.run_day(yesterday)) == {u: GOOD for u in UNIVS} and stage.publish(yesterday) == {u: [] for u in UNIVS}
    service_db.demo_accounts(stage.service, stage.service["dbname"], settings.universities().values())
    counts, ((students, _, _),) = stage.counts(gaon), stage.sql(interns)
    before = stage.sql("select read_count, valid_count, quarantined_count from svc.pipeline_run where source_code = 'INDUSTRY' and university_id = 1")
    assert students > 0 and before[0][2] == 0

    stage.each(lambda s: deliver(s, "CLEAN", today))
    book = openpyxl.load_workbook(gaon.inbox / "GAON" / "industry" / "industry.xlsx")
    book["기업"].append([c.value for c in book["기업"][2]])
    first = [c.value for c in book["현장실습"][2]]
    book["현장실습"].append(["I-99999", "2099999999", *first[2:]])
    (goal,) = [r for r in book["사업목표"].iter_rows(min_row=2) if (r[0].value, r[1].value) == (2026, "INTERN_STUDENTS")]
    goal[3].value = 100_000
    book.save(tmp_path / "실적.xlsx")
    browse(stage, gaon, "올리기", file=str(tmp_path / "실적.xlsx"))
    assert (gaon.inbox / "GAON" / "industry" / "industry.xlsx").read_bytes() == (tmp_path / "실적.xlsx").read_bytes()

    # 틀린 두 행만 격리하고, 나머지로 만든 결과는 어제와 같다
    assert stage.each(lambda s: s.runner.run_day(today)) == {u: GOOD for u in UNIVS} and stage.publish(today) == {u: [] for u in UNIVS}
    # 어제 파일을 오늘의 학생 명단으로 먼저 다시 검사하고(설계서 3장) 새 파일을 검사한다
    again, (run, read, valid, bad) = stage.sql("select run_id, read_count, valid_count, quarantined_count from svc.pipeline_run where source_code = 'INDUSTRY' and university_id = 1 and as_of_date = %s order by started_at", today)
    assert again[1:] == before[0]
    assert (read, valid, bad) == (before[0][0] + 2, before[0][1], 2) and stage.counts(gaon) == counts
    assert stage.sql("select source_table, reason_code from svc.quarantine_item where run_id = %s order by 1", run) == [("COMPANY", "DUPLICATE_EXACT"), ("INTERNSHIP", "STUDENT_NOT_FOUND")]
    assert stage.sql(interns) == [(students, 100_000, "AT_RISK")]
    browse(stage, gaon, "따라가기", day=today.isoformat(), run=run, read=read, valid=valid, students=students)


def size(stage):
    """게시한 데이터의 크기. 두 슬롯이 모두 찬 채로 90일치 지표와 실행 이력까지 있을 때 200MB를 넘지 않는다"""
    assert stage.sql("select count(distinct slot) from svc.student") == [(2,)]
    slots = stage.sql("""select right(c.relname, 1), sum(pg_total_relation_size(c.oid))::bigint from pg_class c
                         where c.relnamespace = 'svc'::regnamespace and c.relispartition and c.relkind = 'r' group by 1 order by 1""")
    # 90일치와, 그보다 앞선 3년의 달마다 하나를 더한다
    stage.sql("""create table past as select n, r.release_id as old, 'past-'||n||'-'||r.release_id as new, r.university_id,
                   (r.as_of_date - 7 - case when n <= 90 then n else 90 + (n - 90) * 31 end)::date as as_of
                 from generate_series(1, 126) n, svc.release r join svc.published_university p using (release_id)""")
    stage.sql("insert into svc.release (release_id, university_id, as_of_date, run_ids, industry_received_at) select new, r.university_id, as_of, run_ids, industry_received_at from past join svc.release r on r.release_id = old")
    columns = ", ".join(c for (c,) in stage.sql("select column_name from information_schema.columns where table_schema = 'svc' and table_name = 'metric_value' and column_name <> 'release_id' and is_generated = 'NEVER'"))
    stage.sql(f"insert into svc.metric_value (release_id, {columns}) select new, {columns.replace('university_id', 'm.university_id')} from past join svc.metric_value m on m.release_id = old")
    stage.sql("""insert into svc.pipeline_run select n||'-'||run_id, p.university_id, source_code, as_of, status, read_count, valid_count, quarantined_count, reread_count, started_at, ended_at, error_code
                 from past join svc.published_university p using (university_id) join svc.pipeline_run r on r.university_id = past.university_id and r.as_of_date = p.last_attempt_as_of where n <= 90""")
    stage.sql("""insert into svc.pipeline_year_count select n||'-'||run_id, y.university_id, survey_year, y.read_count, y.valid_count, y.quarantined_count, y.reread_count
                 from past join svc.published_university p using (university_id) join svc.pipeline_run r on r.university_id = past.university_id and r.as_of_date = p.last_attempt_as_of
                 join svc.pipeline_year_count y using (run_id) where n <= 90""")
    stage.sql("""insert into svc.quarantine_item select n||'-'||run_id, q.university_id, source_table, raw_run_id, row_no, source_record_id, column_name, reason_code, is_derived
                 from past join svc.published_university p using (university_id) join svc.pipeline_run r on r.university_id = past.university_id and r.as_of_date = p.last_attempt_as_of
                 join svc.quarantine_item q using (run_id) where n <= 90""")
    stage.sql("drop table past")
    tables = stage.sql("""select relname, pg_total_relation_size(oid) from pg_class where relnamespace = 'svc'::regnamespace and relname in ('release', 'metric_value', 'pipeline_run', 'pipeline_year_count', 'quarantine_item') order by 1""")
    rows = [(t, stage.sql(f"select count(*) from svc.{t}")[0][0]) for t, _ in tables]
    (total,), = stage.sql("select pg_database_size(current_database())")
    print("\n크기(MB):", {k: round(v / 2**20, 1) for k, v in slots + tables}, "전체", round(total / 2**20, 1), "행 수:", dict(rows), "상세:", stage.counts(stage.schools["GAON"]), stage.counts(stage.schools["NURI"]))
    assert total < 200 * 2**20
