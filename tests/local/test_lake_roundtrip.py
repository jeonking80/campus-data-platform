"""COL-01: Glue 이미지의 PySpark와 DuckDB가 SeaweedFS에서 서로의 Parquet을 같은 값으로 읽는지 확인"""
import datetime as dt
import json
import subprocess
from decimal import Decimal
from zoneinfo import ZoneInfo

import duckdb
import pytest

from conftest import ENV, ROOT, S3_PORT, error_code, s3_client
from pipeline.lake import connect

pytestmark = pytest.mark.local
KST = ZoneInfo("Asia/Seoul")
COLUMNS = ("id", "name", "sido", "score", "ratio", "passed", "employed_on", "updated_at")
ROWS = [
    (1, "김가온", "KR-26", "87.35", 0.1, True, "2026-02-28", "2026-12-23T23:59:59+09:00"),    # 기준일의 마지막 1초
    (2, "뷁누리, \"따옴표\"", "KR-48", "-0.01", 1 / 3, False, None, "2026-12-24T00:00:00+09:00"),  # 다음 기준일
    (3, None, "KR-26", None, None, None, "1999-12-31", None),
    (9007199254740993, "", None, "100.00", 0.0, True, "2024-02-29", "2026-01-01T08:59:59+09:00"),  # 실수로는 못 담는 정수
]
EXPECTED = [(i, n, s, score and Decimal(score), r, p, d and dt.date.fromisoformat(d), t and dt.datetime.fromisoformat(t))
            for i, n, s, score, r, p, d, t in ROWS]
TYPES = {"id": "bigint", "name": "string", "sido": "string", "score": "decimal(5,2)", "ratio": "double",
         "passed": "boolean", "employed_on": "date", "updated_at": "timestamp"}


def glue(*args):
    run = subprocess.run(["docker", "compose", "run", "--rm", "-T", "glue", "tests/local/jobs/storage_roundtrip.py", *args],
                         cwd=ROOT, capture_output=True, text=True, timeout=300)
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
    path = f"s3://lake-refined/{prefix}from_duckdb/part.parquet"
    con = lake("REFINER")
    con.execute("create table t (id bigint, name varchar, sido varchar, score decimal(5,2), ratio double, passed boolean, employed_on date, updated_at timestamptz)")
    con.executemany("insert into t values (?, ?, ?, ?, ?, ?, ?, ?)", EXPECTED)
    con.execute(f"copy t to '{path}' (format parquet)")
    result = glue("read", path)
    assert result["schema"] == TYPES
    got = [tuple(row[c] for c in COLUMNS) for row in result["rows"]]
    assert [(*r[:3], r[3] and Decimal(str(r[3])), *r[4:]) for r in got] == [(*r[:3], r[3] and Decimal(r[3]), *r[4:]) for r in ROWS]


def test_aggregator_cannot_write_or_read_pii(admin, prefix):
    """집계용 키는 DuckDB를 거쳐도 정제 영역만 읽을 수 있다"""
    admin.put_object(Bucket="lake-pii", Key=prefix + "x.parquet", Body=b"x")
    con = lake("AGGREGATOR")
    for sql in (f"copy (select 1 as a) to 's3://lake-refined/{prefix}w.parquet' (format parquet)",
                f"select * from read_parquet('s3://lake-pii/{prefix}x.parquet')"):
        with pytest.raises(duckdb.Error, match="403|Forbidden|AccessDenied"):
            con.execute(sql).fetchall()
    assert error_code(s3_client("ADMIN").head_object, Bucket="lake-refined", Key=prefix + "w.parquet") == "404"
