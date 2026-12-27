"""화면 시험. 작은 대학 2개를 시험용 DB에 실제로 게시한 뒤 화면을 띄워 확인하고, 끝나면 DB를 지운다.
실행: uv run python tests/web/run.py [playwright test의 옵션]. 먼저 web 폴더에서 npm ci와 npm run build를 한다"""
import os
import secrets
import subprocess
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), *(str(ROOT / "tests" / t) for t in ("unit", "refine", "pipeline", "metrics", "publish"))]

from pipeline import service_db  # noqa: E402
from harness import workbook  # noqa: E402
from school import DAYS, UNIVS, World, temporary  # noqa: E402


def fill(gaon):
    """네 가지 표시가 모두 나오는 대학. 050 학과는 fill()에서 이미 숨겨진다"""
    for key, name in (("020", "전년과 비교하는 학과"), ("030", "취업자가 없는 학과"), ("040", "취업대상자가 없는 학과"), ("060", "졸업자가 없는 학과")):
        gaon.add("department", department_key=key, name=name, college="대학")
    for year, employed in ((2025, 21), (2026, 26)):
        for i in range(34):
            p = gaon.graduate("EMP_HEALTH_INS" if i < employed else None, gaon.home if i % 3 else "KR-11", date(year, 1, 5), "020", date(year, 2, 20))
            gaon.course(p, date(year, 4, 1), "COMPLETED" if i % 4 else "IN_PROGRESS", 100 if i % 4 else 50)
            gaon.program(p, year, "COMPLETED" if i % 6 else "ABSENT")
            if i % 3 == 0:                          # 졸업하기 전의 실습. 참여 여부로 나눈 취업률이 생긴다
                gaon.intern(p, date(year - 1, 7, 1), days=(28, 56, 84)[i % 9 // 3], status="COMPLETED" if i % 2 else "DROPPED")
    for _ in range(20):
        gaon.graduate(dept="030")
        gaon.graduate(dept="040", foreign=True)
        gaon.course(gaon.student("060"))
    for p in [r["student_key"] for r in gaon.rows["student"]][-8:]:        # 수료율을 목표보다 낮춘다
        gaon.intern(p, status="DROPPED")
    # 목표. 기준연도보다 늘어남, 기준값 0, 목표값 0, 산식 버전이 다름, 기준연도보다 줄어듦, 실적을 계산할 수 없음
    gaon.target("INTERN_COMPLETION_RATE", 95, base=40)
    gaon.target("COMPANY_COUNT", 1, base=0)
    gaon.target("INTERN_STUDENTS", 0)
    gaon.target("WEIGHTED_EMP_RATE", 60, version=2, base=30)
    gaon.target("LOCAL_SETTLE_RATE", 90, base=99)
    gaon.target("INTERN_STUDENT_RATE", 20, year=2025)
    for p in [r["student_key"] for r in gaon.rows["student"]][:10]:       # 취업 지표가 없는 연도
        gaon.program(p, 2024)


def companies(gaon, nuri):
    """협약 상태가 모두 있고 두 쪽이 되는 기업. 게시 기준일은 2026-12-20이고, 만료 임박은 그날부터 60일 뒤까지다"""
    ends = (date(2028, 2, 29), None, date(2026, 12, 19), date(2026, 12, 20), date(2027, 2, 18), date(2027, 2, 19))
    for n in range(30):
        gaon.add("company", company_key=f"G-{n:04}", name=f"시험정밀{n:04}", sido_code=("KR-26", "KR-11", "KR-41")[n % 3], agreement_from=date(2023, 3, 1), agreement_to=ends[n % 6])
    nuri.add("company", company_key="N-0001", name="누리에만있는기업", sido_code="KR-50", agreement_from=date(2024, 1, 1), agreement_to=None)


# 학번의 끝자리. 셋 다 교수의 담당 학생이고 4학년이다. SCRIPT는 실습에도 참여했다
FORMULA, SCRIPT, FAILS = 33, 45, 37


def people(school):
    """화면에서 문제가 될 수 있는 이름과, 담당이 끝난 학생"""
    for n, name in ((FORMULA, "=1+1"), (SCRIPT, "<script>window.hacked = 1</script>&\"'"), (FAILS, "기록실패학생")):
        school.pii[n].update(full_name=name, phone=f"000-1234-{n:04}", email=f"{n}@example.invalid")
    school.add("advisor_assignment", student_key=school.pii[1]["student_key"], professor_key=school.rows["professor"][0]["professor_key"], started_on=date(2024, 3, 1), ended_on=date(2025, 2, 28))


# 열람 기록을 남기지 못하는 학생. DB 오류에 학번과 이름이 들어 있다
FAILURE = """
    create function public.fail() returns trigger language plpgsql as $$ begin raise exception '기록 실패 {student_no}' using detail = '{full_name}'; end $$;
    create trigger fail before insert on svc.access_log for each row when (new.student_key = '{student_key}') execute function public.fail();
    -- 체험 계정의 내려받기 한도를 넘긴 것과 같은 오류. 한도 자체는 구조 시험에서 본다
    create function public.limited() returns trigger language plpgsql as $$ begin raise exception '한도' using errcode = 'DL001'; end $$;
    create trigger limited before insert on svc.access_log for each row when (new.resource = 'STUDENT_DOWNLOAD' and new.university_id = 9) execute function public.limited();
"""


def bad(count, reason, column=None, derived=False, record=None):
    """격리한 행. 원래 값에 학번이 들어 있다"""
    return [{"origin": "INPUT", "row_key": None, "row_no": 900 + n, "source_record_id": record and f"{record}{n}", "column_name": column, "reason_code": reason, "is_derived": derived,
             "other_reasons": [], "raw": '{"학번": "2022010001"}'} for n in range(count)]


# 게시한 뒤에 DB에서 바로 고치는 것. 작은 대학에서는 나오지 않는 상태를 만든다
ADJUST = """
    -- 겹쳐 읽은 행, 어제부터 격리 중인 행
    update svc.pipeline_run set read_count = read_count + 7, reread_count = 7 where source_code = 'HAKSA_GRADE' and as_of_date = '2026-12-20' and university_id = 1;
    insert into svc.quarantine_item (run_id, university_id, source_table, raw_run_id, row_no, source_record_id, column_name, reason_code)
      select run_id, 1, 'GRADE', 'YESTERDAY', 5, '55', 'SCORE', 'RANGE_INVALID' from svc.pipeline_run where source_code = 'HAKSA_GRADE' and as_of_date = '2026-12-20' and university_id = 1;
    -- 게시에 쓴 실행보다 나중에 실패한 실행과 중단된 실행
    insert into svc.pipeline_run (run_id, university_id, source_code, as_of_date, status, started_at, ended_at, error_code)
      values ('LATER-FAILED', 1, 'EMPLOYMENT', '2026-12-20', 'FAILED', '2026-12-21 09:00:00+09', '2026-12-21 09:21:45+09', 'SOURCE_UNAVAILABLE');
    insert into svc.pipeline_run (run_id, university_id, source_code, as_of_date, status, read_count, valid_count, quarantined_count, reread_count, started_at, ended_at, quarantine_listed)
      values ('LATER-BLOCKED', 1, 'INDUSTRY', '2026-12-20', 'BLOCKED', 1234, 1200, 34, 0, '2026-12-21 09:30:00+09', '2026-12-21 09:30:42+09', true);
    insert into svc.quarantine_item (run_id, university_id, source_table, raw_run_id, row_no, reason_code, is_derived)
      select 'LATER-BLOCKED', 1, 'INTERNSHIP', 'LATER-BLOCKED', n, 'PARENT_QUARANTINED', true from generate_series(1, 34) n;
    -- 조사연도별 기록이 생기기 전의 실행
    delete from svc.pipeline_year_count using svc.pipeline_run r where r.run_id = pipeline_year_count.run_id and r.as_of_date = '2026-12-19' and r.university_id = 2;
    -- 지난 기준일의 격리 목록을 읽지 못한 원천
    update svc.pipeline_run set quarantine_listed = false where as_of_date = '2026-12-18' and university_id = 2 and source_code = 'HAKSA_GRADE';
    delete from svc.quarantine_item using svc.pipeline_run r where r.run_id = quarantine_item.run_id and r.as_of_date = '2026-12-18' and r.university_id = 2;
    -- 누리대: 산식 버전 2, 전년이 비공개, 산학협력 파일 없음
    insert into svc.metric_value (release_id, university_id, metric_code, formula_version, ref_year, department_key, department_name, segment, status, numerator, denominator, value, period_state)
      select release_id, university_id, metric_code, 2, ref_year, department_key, department_name, segment, status, numerator, denominator, case when metric_code = 'EMP_RATE' then value - 11.1 else value end, period_state
      from svc.metric_value join svc.published_university using (release_id, university_id) where university_id = 2;
    insert into svc.metric_value (release_id, university_id, metric_code, formula_version, ref_year, status, period_state)
      select release_id, 2, 'EMP_RATE', 2, 2025, 'SUPPRESSED', 'FINAL' from svc.published_university where university_id = 2;
    -- 누리대: 달성률이 경계에 있는 목표와, 실적을 숨긴 지표의 목표. 앞의 버전에는 다른 목표를 둔다
    update svc.metric_value m set target_state = 'SET', target_value = case formula_version when 2 then m.value * 100 / g.pct else 1 end
      from (values ('COMPANY_COUNT', 79.9), ('INTERN_COMPLETION_RATE', 80.0), ('LOCAL_SETTLE_RATE', 99.9), ('LOCAL_EMP_RATE', 100.0), ('PROGRAM_COMPLETION_RATE', 79.95)) g(code, pct), svc.published_university p
      where p.university_id = 2 and m.release_id = p.release_id and m.metric_code = g.code and m.ref_year = 2026 and m.department_key = '*' and m.segment = '*';
    update svc.metric_value set target_state = 'SET', target_value = 70, base_year = 2023, base_value = 60 where university_id = 2 and metric_code = 'EMP_RATE' and ref_year = 2025 and formula_version = 2;
    update svc.release set industry_received_at = null where university_id = 2;
"""


def seed(admin, name, ops_login, folder):
    world = World(admin, name, ops_login, folder)
    gaon = world.schools["GAON"]
    fill(gaon)
    companies(gaon, world.schools["NURI"])
    gaon.bad = {"EMPLOYMENT": bad(3, "DUPLICATE_EXACT", record="70") + [{**r, "row_no": 950} for r in bad(1, "STUDENT_NOT_FOUND", "STUDENT_NO", record="71")],
                "GRADE": bad(2, "RANGE_INVALID", "SCORE", record="80"), "INTERNSHIP": bad(105, "PARENT_QUARANTINED", derived=True, record="I-")}
    world.schools["NURI"].bad = {"GRADE": bad(2, "RANGE_INVALID", "SCORE", record="90")}
    for school in world.schools.values():
        people(school)
    world.sql("update svc.published_state set min_gap = '0'")
    before = DAYS[0] - timedelta(days=1)         # 게시하지 않고 지나간 날. 하루에 두 번 실행했다
    world.save(before)
    gaon.save(before, "EMPLOYMENT", hour=6)
    world.save(DAYS[0])
    world.publish(DAYS[0])
    gaon.save(DAYS[0], "EMPLOYMENT", hour=6)             # 게시한 날을 다시 처리하고, 게시는 다음 날 것만 했다
    world.save(DAYS[1], NURI="LMS")
    world.publish(DAYS[1])
    world.sql(ADJUST)
    service_db.demo_accounts(admin, name, UNIVS.values())
    world.sql(FAILURE.format(**gaon.pii[FAILS]))
    for code, school in world.schools.items():
        for role, person in (("PROFESSOR", school.rows["professor"][0]["professor_key"]), ("STUDENT", school.pii[SCRIPT]["student_key"])):
            world.sql("update svc.user_account set person_key = %s where issuer = %s and subject = %s", (person, f"demo:{code}", role))
    world.sql("""insert into svc.university values (8, 'EMPTY', '게시 전 대학교', 'KR-11'), (9, 'FAILED', '첫 게시 실패 대학교', 'KR-11');
        insert into svc.published_university (university_id, last_attempt_as_of, last_attempt_status, last_attempt_at, last_failed_sources) values (9, '2026-12-20', 'FAILED', now(), '{HAKSA}');
        insert into svc.sso_config (issuer, university_id, client_id) values ('demo:EMPTY', 8, 'demo'), ('demo:FAILED', 9, 'demo');
        insert into svc.user_account (university_id, issuer, subject, role) values (8, 'demo:EMPTY', 'UNIV_ADMIN', 'UNIV_ADMIN'), (9, 'demo:FAILED', 'UNIV_ADMIN', 'UNIV_ADMIN'), (1, 'demo:GAON', 'LEAVER', 'UNIV_ADMIN');
        -- 체험 계정이 아닌 사람들. 관리 화면에서 바꿀 수 있다
        insert into svc.sso_config (issuer, university_id, client_id) values ('https://idp.example/empty', 8, 'web'), ('https://idp.example/platform', null, 'web');
        insert into svc.user_account (university_id, issuer, subject, role, person_key, display_name) select 8, 'https://idp.example/empty', r, r, case when r in ('STUDENT', 'PROFESSOR') then gen_random_uuid() end, '처음 ' || r
          from unnest(array['STUDENT', 'PROFESSOR', 'CAREER_STAFF', 'PROJECT_STAFF', 'UNIV_ADMIN']) r;
        insert into svc.user_account (issuer, subject, role, display_name) select 'https://idp.example/platform', r, r, '처음 ' || r from unnest(array['PLATFORM_ADMIN', 'DATA_OPERATOR']) r""")


def main():
    with temporary() as (admin, name, ops_login), tempfile.TemporaryDirectory() as folder:
        seed(admin, name, ops_login, Path(folder))
        Path(folder, "실적.xlsx").write_bytes(workbook())
        login, password = f"{name}_web", secrets.token_hex(16)
        with psycopg.connect(**admin, autocommit=True) as con:      # 실제 app_user의 비밀번호는 바꾸지 않는다
            con.execute(f"create role {login} login password '{password}' in role app_user")
        url = "postgresql://{user}:{password}@{host}:{port}/{dbname}".format
        env = {**os.environ, "DATABASE_URL": url(**{**admin, "user": login, "password": password, "dbname": name}), "TEST_ADMIN_URL": url(**{**admin, "dbname": name}),
               "SESSION_SECRET": secrets.token_hex(32), "DEMO_LOGIN": "1", "SERVER_LOG": f"{folder}/server.log", "PYTHON": sys.executable,
               "INDUSTRY_INBOX": f"{folder}/inbox", "INDUSTRY_FILE": f"{folder}/실적.xlsx"}
        try:
            return subprocess.run(["npx", "playwright", "test", *sys.argv[1:]], cwd=ROOT / "web", env=env).returncode
        finally:
            with psycopg.connect(**admin, autocommit=True) as con:
                con.execute(f"revoke app_user from {login}")
                con.execute(f"drop role {login}")


if __name__ == "__main__":
    raise SystemExit(main())
