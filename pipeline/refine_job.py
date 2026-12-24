"""Glue에서 실행하는 정제 작업의 시작점. 한 줄에 요청(JSON) 하나를 받아 'RESULT {...}' 한 줄로 답한다. 입력이 끝나면 끝난다.
Spark를 띄우는 데 정제보다 오래 걸리므로, 한 번 띄워 여러 원천을 처리한다."""
import json
import os

from awsglue.context import GlueContext
from pyspark.context import SparkContext

from pipeline.refine import main

if __name__ == "__main__":
    spark = GlueContext(SparkContext.getOrCreate()).spark_session
    prefix = os.environ.get("LAKE_PREFIX", "")      # 시험이 자기 경로 아래만 쓰게 한다
    with open("/tmp/stdin", encoding="utf-8") as lines:     # scripts/glue_submit.sh가 표준 입력을 이어 준 파이프
        main(spark, lambda bucket, path: f"s3://{bucket}/{prefix}{path}", os.environ["STUDENT_KEY_SECRET"], map(json.loads, lines))
    spark.stop()
