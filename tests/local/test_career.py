"""취업관리 시스템(Laravel)의 같은 데이터를 CSV와 API로 수집한 결과를 비교한다 (PHP-08, 시나리오 6).
실제 Laravel, Oracle, LMS DB, 저장소, Glue를 쓴다. 먼저 career 폴더에서 composer install을 한다"""
import os
import secrets
import shutil
import socket
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pyarrow.parquet as pq
import pytest
from psycopg import sql

from conftest import ENV
from generator import career, load
from generator.timeline import DAYS
from pipeline import rules, settings
from pipeline.career import CareerApi
from pipeline.runner import DEPENDS
from test_collect import drop_test_schemas, ops_db  # noqa: F401
from test_days import GOOD, UNIVS, School
from test_refine import filesystem, place  # noqa: F401
from test_scenarios import before_hiding, data, deliver  # noqa: F401

pytestmark = pytest.mark.local
TODAY = DAYS[-1]


@pytest.fixture(scope="module")
def laravel(data):  # noqa: F811
    """시험용 DB에 CLEAN 세트를 넣고 서버를 띄운다"""
    name = f"career_test_{secrets.token_hex(4)}"
    database = {"DB_DATABASE": name, "DB_PORT": ENV.get("LMS_PORT", "5433"), "DB_PASSWORD": ENV["CAREER_PASSWORD"]}
    career.create_databases(ENV, name)
    server = None
    try:
        career.fill(ENV, data / "CLEAN", **database)
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
        server = subprocess.Popen(["php", "-S", f"127.0.0.1:{port}", "-t", "public"], cwd=career.FOLDER, env={**os.environ, **database}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", port)) == 0:
                    break
            time.sleep(0.1)
        yield port, database
    finally:
        if server:
            server.terminate()
            server.wait()
        with load.lms_admin(ENV) as con:
            con.autocommit = True
            con.execute(sql.SQL("drop database {} with (force)").format(sql.Identifier(name)))


def test_php08_csv_and_api_give_the_same_result(laravel, data, ops_db, admin, place, filesystem, tmp_path):  # noqa: F811
    port, database = laravel
    schools = {u: School(u, data, ops_db, place, filesystem, tmp_path / u) for u in UNIVS}

    def each(work):
        with ThreadPoolExecutor(2) as pool:
            return dict(zip(UNIVS, pool.map(work, schools.values())))

    def result(s):
        return s.runs(TODAY), s.hashes(TODAY), before_hiding(s, TODAY), s.metrics(TODAY)

    def original(s):
        """저장한 원본 표. 행 번호까지 들어 있다"""
        folder = rules.folder("EMPLOYMENT", s.univ.code, {"as_of": TODAY.isoformat(), "run_id": s.runs(TODAY)["EMPLOYMENT"]})
        return pq.read_table(f"lake-raw/{s.prefix}{folder}/EMPLOYMENT.parquet", filesystem=s.fs).to_pylist()

    try:
        for s in schools.values():
            deliver(s, "CLEAN", TODAY)
            # 생성기의 파일 대신 취업관리 시스템이 내보낸 CSV를 쓴다
            career.artisan("career:export", s.univ.code, TODAY, s.inbox / s.univ.code / "employment", **database)
        assert each(lambda s: s.runner.run_day(TODAY)) == {u: GOOD for u in UNIVS}
        by_csv, raw_csv = each(result), each(original)

        for s in schools.values():
            s.runner.career = CareerApi(port, ENV[f"CAREER_API_{s.univ.code}_PASSWORD"])
            shutil.rmtree(s.inbox / s.univ.code / "employment")         # CSV를 읽으면 실패한다
        assert each(lambda s: s.runner.run_day(TODAY, recollect=["EMPLOYMENT"])) == {u: GOOD for u in UNIVS}
        by_api = each(result)
        for u in UNIVS:
            (runs, *before), (again, *after) = by_csv[u], by_api[u]
            assert {k for k in DEPENDS if runs[k] != again[k]} == {"EMPLOYMENT"}
            assert before == after and len(after[-1]) > 100
        assert each(original) == raw_csv
        print({u: {"행": len(raw_csv[u]), "숨기기 전 지표": len(by_api[u][2]), "공개 지표": len(by_api[u][3])} for u in UNIVS})

        # 비교가 차이를 알아보는지: 한 건을 미취업으로 고치면 결과가 달라진다
        gaon = schools["GAON"]
        with psycopg.connect(**settings.postgres(ENV, "LMS_PORT", 5433, dbname=database["DB_DATABASE"], user="career", password=ENV["CAREER_PASSWORD"])) as con:
            con.execute("""update employments set outcome_code = 'N01' where id = (select min(id) from employments where outcome_code = 'E01' and survey_year = 2026)""")
        assert gaon.runner.run_day(TODAY, recollect=["EMPLOYMENT"]) == GOOD
        changed = result(gaon)
        assert changed[1] != by_api["GAON"][1] and changed[2] != by_api["GAON"][2]
    finally:
        for s in schools.values():
            s.engine.close()
