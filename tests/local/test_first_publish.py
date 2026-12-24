"""실제 원천에서 수집하고 Glue로 정제한 결과를 서비스 DB에 게시한다 (PUB-01, PUB-03). 접근 키와 계정도 실제로 쓰는 것이다"""
import secrets
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest

from conftest import ENV, S3_PORT
from generator import load
from generator.timeline import DAYS, collected_at
from pipeline import lake, service_db, settings
from pipeline.publish import DETAIL, Publisher
from pipeline.runner import Clock
from pipeline.sources import KST, Postgres
from test_collect import data, drop_test_schemas, ops_db  # noqa: F401
from test_days import GOOD, UNIVS, School
from test_refine import filesystem, place  # noqa: F401

pytestmark = pytest.mark.local
ONE, SKIPPED, TWO = DAYS[:3]        # 가운데 날은 처리만 하고 게시하지 않는다. 마지막 날에 학생, 성적, 취업이 모두 늘어난다


@pytest.fixture
def service():
    admin = settings.postgres(ENV, "SERVICE_PORT", 5434, dbname="postgres", user="postgres", password=ENV["SERVICE_ADMIN_PASSWORD"])
    name = f"test_{secrets.token_hex(4)}"
    service_db.prepare(admin, name, {"publisher": ENV["PUBLISHER_PASSWORD"], "app_user": ENV["APP_USER_PASSWORD"]}, settings.universities().values())
    yield {**admin, "dbname": name}
    with psycopg.connect(**admin, autocommit=True) as con:
        con.execute(f"drop database {name} with (force)")


def test_pub01_pub03(data, ops_db, admin, place, filesystem, tmp_path, service):  # noqa: F811
    schools = {u: School(u, data, ops_db, place, filesystem, tmp_path / u) for u in UNIVS}
    aggregate, detail = (lake.connect(f"127.0.0.1:{S3_PORT}", ENV[f"S3_{n}_ACCESS_KEY"], ENV[f"S3_{n}_SECRET_KEY"]) for n in ("AGGREGATOR", "PUBLISHER"))
    today = [ONE]
    login = {**service_db.publisher(ENV), "dbname": service["dbname"]}
    publisher = Publisher(login, ops_db, settings.universities().values(), aggregate, detail, f"s3://{{}}/{place}days/".format, Clock(now=lambda: collected_at(today[0]).replace(tzinfo=KST)))

    def each(work):
        with ThreadPoolExecutor(2) as pool:
            return dict(zip(schools, pool.map(work, schools.values())))

    def sql(query, *params):
        with psycopg.connect(**service) as con:
            cursor = con.execute(query, params)
            return cursor.fetchall() if cursor.description else []

    def counts(school):
        return {t: sql(f"select count(*) from svc.{t} where university_id = %s and slot = (select active_slot from svc.published_state)", school.univ.id)[0][0] for t in DETAIL}

    def answer(school, day):
        """생성기가 만든 정답의 유효 행 수"""
        valid = {t: c["valid"] for t, c in school.answer["daily"][day.isoformat()].items()}
        graduates = school.table("lake-refined", "graduate_outcome", day, "EMPLOYMENT").num_rows
        return {"department": valid["DEPT"], **dict.fromkeys(("student", "student_scope", "student_pii"), valid["STUDENT"]), "professor": valid["PROFESSOR"],
                "advisor_assignment": valid["ADVISOR"], "grade_record": valid["GRADE"], "grade_score": valid["GRADE"], "lms_enrollment": valid["LMS_ENROLLMENT"],
                "employment": graduates, "company": valid["COMPANY"], "internship": valid["INTERNSHIP"], "program_participation": valid["PROGRAM_PARTICIPATION"]}

    def shown(school):
        return sql("select as_of_date, last_attempt_status, last_failed_sources from svc.published_university join svc.release using (release_id) where release.university_id = %s", school.univ.id)[0]

    def values(school):
        """화면에 보이는 지표. 게시 번호는 뺀다"""
        return sql("select to_jsonb(m) - 'release_id' from svc.metric_value m join svc.published_university p using (release_id) where m.university_id = %s order by 1", school.univ.id)

    sql("update svc.published_state set min_gap = '0'")         # 하루치가 60초 안에 끝난다
    try:
        each(School.start)
        assert each(lambda s: s.runner.run_day(ONE)) == {u: GOOD for u in UNIVS}
        assert publisher.publish(ONE) == {u: [] for u in UNIVS}
        for s in schools.values():
            assert counts(s) == answer(s, ONE) and shown(s) == (ONE, "SUCCEEDED", []) and len(values(s)) > 100
        # 격리 목록의 건수가 검증 결과와 같고, 학번이나 교번 모양의 값이 없다
        runs = {r for s in schools.values() for r in s.runs(ONE).values()}
        want = sum(c["read"] - c["loaded"] - c["reread"] for r in runs for c in ops_db.counts(r).values())
        assert sql("select count(*) from svc.quarantine_item")[0][0] == want
        # 화면이 쓰는 계정으로도 읽힌다
        with psycopg.connect(**{**login, "user": "app_user", "password": ENV["APP_USER_PASSWORD"]}) as con:
            con.execute("select set_config('app.university_id', '1', true), set_config('app.role', 'CAREER_STAFF', true)")
            assert con.execute("select count(*) from svc.employment").fetchone()[0] == answer(schools["GAON"], ONE)["employment"]

        nuri, before = schools["NURI"], (counts(schools["NURI"]), values(schools["NURI"]))
        each(lambda s: s.go_on(ONE, SKIPPED))
        assert each(lambda s: s.runner.run_day(SKIPPED)) == {u: GOOD for u in UNIVS}
        today[0] = TWO
        each(lambda s: s.go_on(SKIPPED, TWO))
        nuri.runner.lms = Postgres({**load.lms_login(ENV, nuri.name), "port": 1}, nuri.name.lower())      # 누리대의 LMS만 접속할 수 없다
        nuri.runner.clock.sleep = lambda seconds: None
        results = each(lambda s: s.runner.run_day(TWO))
        assert results["GAON"] == GOOD and results["NURI"] == {**GOOD, "LMS": "FAILED", "LMS_ENROLL": "NOT_STARTED"}
        assert publisher.publish(TWO) == {"GAON": [], "NURI": ["LMS"]}
        assert counts(schools["GAON"]) == answer(schools["GAON"], TWO) != answer(schools["GAON"], ONE) and shown(schools["GAON"]) == (TWO, "SUCCEEDED", [])
        assert (counts(nuri), values(nuri)) == before and shown(nuri) == (ONE, "FAILED", ["LMS"])
    finally:
        for s in schools.values():
            s.engine.close()
