"""화면 시험. 작은 대학 2개를 시험용 DB에 실제로 게시한 뒤 화면을 띄워 확인하고, 끝나면 DB를 지운다.
실행: uv run python tests/web/run.py [playwright test의 옵션]. 먼저 web 폴더에서 npm ci와 npm run build를 한다"""
import os
import secrets
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), *(str(ROOT / "tests" / t) for t in ("unit", "refine", "pipeline", "metrics", "publish"))]

from pipeline import service_db  # noqa: E402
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
    for _ in range(20):
        gaon.graduate(dept="030")
        gaon.graduate(dept="040", foreign=True)
        gaon.course(gaon.student("060"))
    for p in [r["student_key"] for r in gaon.rows["student"]][:10]:       # 취업 지표가 없는 연도
        gaon.program(p, 2024)


def seed(admin, name, ops_login, folder):
    world = World(admin, name, ops_login, folder)
    fill(world.schools["GAON"])
    world.sql("update svc.published_state set min_gap = '0'")
    world.save(DAYS[0])
    world.publish(DAYS[0])
    world.save(DAYS[1], NURI="LMS")
    world.publish(DAYS[1])
    service_db.demo_accounts(admin, name, UNIVS.values())
    world.sql("""insert into svc.university values (8, 'EMPTY', '게시 전 대학교', 'KR-11'), (9, 'FAILED', '첫 게시 실패 대학교', 'KR-11');
        insert into svc.published_university (university_id, last_attempt_as_of, last_attempt_status, last_attempt_at, last_failed_sources) values (9, '2026-12-20', 'FAILED', now(), '{HAKSA}');
        insert into svc.sso_config (issuer, university_id, client_id) values ('demo:EMPTY', 8, 'demo'), ('demo:FAILED', 9, 'demo');
        insert into svc.user_account (university_id, issuer, subject, role) values (8, 'demo:EMPTY', 'UNIV_ADMIN', 'UNIV_ADMIN'), (9, 'demo:FAILED', 'UNIV_ADMIN', 'UNIV_ADMIN'), (1, 'demo:GAON', 'LEAVER', 'UNIV_ADMIN')""")


def main():
    with temporary() as (admin, name, ops_login), tempfile.TemporaryDirectory() as folder:
        seed(admin, name, ops_login, Path(folder))
        login, password = f"{name}_web", secrets.token_hex(16)
        with psycopg.connect(**admin, autocommit=True) as con:      # 실제 app_user의 비밀번호는 바꾸지 않는다
            con.execute(f"create role {login} login password '{password}' in role app_user")
        url = "postgresql://{user}:{password}@{host}:{port}/{dbname}".format
        env = {**os.environ, "DATABASE_URL": url(**{**admin, "user": login, "password": password, "dbname": name}), "TEST_ADMIN_URL": url(**{**admin, "dbname": name}),
               "SESSION_SECRET": secrets.token_hex(32), "DEMO_LOGIN": "1"}
        try:
            return subprocess.run(["npx", "playwright", "test", *sys.argv[1:]], cwd=ROOT / "web", env=env).returncode
        finally:
            with psycopg.connect(**admin, autocommit=True) as con:
                con.execute(f"revoke app_user from {login}")
                con.execute(f"drop role {login}")


if __name__ == "__main__":
    raise SystemExit(main())
