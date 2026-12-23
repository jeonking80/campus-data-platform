"""COL-01용 PySpark 작업. Glue 이미지 안에서 실행한다.
write: 여러 자료형의 표를 S3에 Parquet으로 쓴다. read: DuckDB가 쓴 파일을 읽어 JSON 한 줄로 출력한다."""
import json
import sys

from awsglue.context import GlueContext
from pyspark.context import SparkContext

mode, path = sys.argv[1:3]
spark = GlueContext(SparkContext.getOrCreate()).spark_session
SCHEMA = "id bigint, name string, sido string, score decimal(5,2), ratio double, passed boolean, employed_on date, updated_at timestamp"
if mode == "write":
    df = spark.createDataFrame([json.loads(line) for line in sys.argv[3].splitlines()], "id bigint, name string, sido string, score string, ratio double, passed boolean, employed_on string, updated_at string")
    types = dict(c.strip().split(" ", 1) for c in SCHEMA.replace("(5,2)", "(5;2)").split(","))
    df = df.selectExpr(*[f"cast({c} as {t.replace(';', ',')}) as {c}" for c, t in types.items()])
    df.repartition(3).write.mode("errorifexists").partitionBy("sido").parquet(path)
    print("RESULT " + json.dumps({"spark": spark.version, "rows": df.count(), "timezone": spark.conf.get("spark.sql.session.timeZone")}))
else:
    df = spark.read.parquet(path).orderBy("id")
    rows = [r[0] for r in df.selectExpr("to_json(struct(*), map('ignoreNullFields', 'false', 'timestampFormat', \"yyyy-MM-dd'T'HH:mm:ssXXX\")) as j").collect()]
    print("RESULT " + json.dumps({"schema": dict(df.dtypes), "rows": [json.loads(r) for r in rows]}, ensure_ascii=False))
spark.stop()
