"""COL-01: Glue 이미지의 PySpark와 DuckDB가 SeaweedFS에서 서로의 Parquet을 같은 값으로 읽는지 확인"""
import datetime as dt
import json
import subprocess
from decimal import Decimal

import duckdb
import pytest

from conftest import ENV, ROOT, S3_PORT, error_code, s3_client
from pipeline.lake import connect

pytestmark = pytest.mark.local
# student_key는 문자열로 저장한다. DuckDB의 UUID 형식은 Parquet에서 16바이트 값이 되어 Spark가 문자열로 읽지 못한다
TYPES = {"id": "bigint", "student_key": "string", "dept_code": "string", "name": "string", "sido": "string",
         "score": "decimal(5,2)", "ratio": "double", "passed": "boolean", "employed_on": "date", "updated_at": "timestamp"}
COLUMNS = tuple(TYPES)
# 학과 코드는 모두 숫자 모양이어야 한다. 'D01'이 하나라도 섞이면 Spark가 추론을 켠 상태에서도 문자열로 읽어 시험이 통과한다
ROWS = [
    # 기준일의 마지막 100만분의 1초
    (1, "0b7e5a52-6c1f-8a3e-9d44-1f2e3d4c5b6a", "010", "김가온", "KR-26", "87.35", 0.1, True, "2026-02-28", "2026-12-23T23:59:59.999999+09:00"),
    # 다음 기준일의 시작
    (2, "00000000-0000-8000-8000-000000000000", "010", "뷁누리, \"따옴표\"", "KR-48", "-0.01", 1 / 3, False, None, "2026-12-24T00:00:00+09:00"),
    (3, None, "030", None, "KR-26", None, None, None, "1999-12-31", None),
    # 실수로는 담을 수 없는 정수
    (9007199254740993, "ffffffff-ffff-8fff-bfff-ffffffffffff", "020", "", None, "0.00", 0.0, True, "2024-02-29", "2026-01-01T08:59:59.000001+09:00"),
]


def optional(convert, value):
    return None if value is None else convert(value)


EXPECTED = [(*r[:5], optional(Decimal, r[5]), *r[6:8], optional(dt.date.fromisoformat, r[8]), optional(dt.datetime.fromisoformat, r[9]))
            for r in ROWS]


def glue(*args):
    # 12GB 이미지를 시험 도중에 받다가 시간 초과로 실패하지 않도록, 없으면 바로 알린다
    run = subprocess.run(["docker", "compose", "run", "--rm", "-T", "--pull", "never", "glue", "tests/local/jobs/storage_roundtrip.py", *args],
                         cwd=ROOT, capture_output=True, text=True, timeout=300)
    assert "No such image" not in run.stderr, "Glue 이미지가 없습니다. 먼저 실행하세요: docker compose --profile job pull glue"
    assert run.returncode == 0, run.stdout[-1500:] + run.stderr[-3500:]
    return json.loads(next(line for line in run.stdout.splitlines() if line.startswith("RESULT "))[7:])


def lake(identity):
    return connect(f"127.0.0.1:{S3_PORT}", ENV[f"S3_{identity}_ACCESS_KEY"], ENV[f"S3_{identity}_SECRET_KEY"])


def test_spark_writes_duckdb_reads(admin, prefix):
    path = f"lake-refined/{prefix}from_spark"
    lines = "\n".join(json.dumps(dict(zip(COLUMNS, row)), ensure_ascii=False) for row in ROWS)
    assert glue("write", f"s3://{path}", lines) == {"spark": "3.5.4-amzn-0", "rows": 4, "timezone": "Asia/Seoul"}
    con = lake("AGGREGATOR")
    source = f"read_parquet('s3://{path}/**/*.parquet', hive_partitioning = true)"
    assert con.execute(f"select {', '.join(COLUMNS)} from {source} order by id").fetchall() == EXPECTED
    types = dict(con.execute(f"select column_name, column_type from (describe select * from {source})").fetchall())
    assert (types["score"], types["employed_on"], types["updated_at"]) == ("DECIMAL(5,2)", "DATE", "TIMESTAMP WITH TIME ZONE")


def test_duckdb_writes_spark_reads(admin, prefix):
    """학과 코드 '010'처럼 숫자로 보이는 경로 값도 문자열로 읽어야 한다"""
    path = f"s3://lake-refined/{prefix}from_duckdb"
    con = lake("REFINER")
    con.execute("""create table t (id bigint, student_key varchar, dept_code varchar, name varchar, sido varchar, score decimal(5,2),
                   ratio double, passed boolean, employed_on date, updated_at timestamptz)""")
    con.executemany(f"insert into t values ({', '.join('?' * len(COLUMNS))})", EXPECTED)
    con.execute(f"copy t to '{path}' (format parquet, partition_by (dept_code))")
    result = glue("read", path)
    assert result["schema"] == TYPES
    got = [json.loads(line, parse_float=Decimal) for line in result["rows"]]
    assert [(*(r[c] for c in COLUMNS[:6]), optional(float, r["ratio"]), r["passed"], optional(dt.date.fromisoformat, r["employed_on"]),
             optional(dt.datetime.fromisoformat, r["updated_at"])) for r in got] == EXPECTED


def test_aggregator_cannot_write_or_read_pii(admin, prefix):
    """집계용 키는 DuckDB를 거쳐도 정제 영역만 읽을 수 있다"""
    admin.put_object(Bucket="lake-pii", Key=prefix + "x.parquet", Body=b"x")
    con = lake("AGGREGATOR")
    for sql in (f"copy (select 1 as a) to 's3://lake-refined/{prefix}w.parquet' (format parquet)",
                f"select * from read_parquet('s3://lake-pii/{prefix}x.parquet')"):
        with pytest.raises(duckdb.Error, match="403|Forbidden|AccessDenied"):
            con.execute(sql).fetchall()
    assert error_code(s3_client("ADMIN").head_object, Bucket="lake-refined", Key=prefix + "w.parquet") == "404"


def test_glue_container_has_no_secrets():
    """작업 컨테이너에는 자기 키만 있고 .env와 다른 키 파일은 없다"""
    script = "ls -A /work; env | cut -d= -f1"
    run = subprocess.run(["docker", "compose", "run", "--rm", "-T", "--pull", "never", "-u", "0", "--entrypoint", "bash", "glue", "-c", script],
                         cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr[-1500:]
    names = set(run.stdout.split())
    assert {"scripts", "pipeline", "tests", "AWS_ACCESS_KEY_ID"} <= names      # 명령이 실제로 실행됐는지
    assert not names & ({".env", ".local", "compose.yaml", *ENV} - {"STUDENT_KEY_SECRET"})        # 가명 키는 정제 작업이 만든다
