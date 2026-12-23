"""Glue에서 실행하는 정제 작업의 시작점. 인자는 요청 목록(JSON)이고, 요청마다 건수를 'RESULT {...}' 한 줄로 출력한다."""
import json
import os
import sys

from awsglue.context import GlueContext
from pyspark.context import SparkContext

from pipeline.refine import main

if __name__ == "__main__":
    spark = GlueContext(SparkContext.getOrCreate()).spark_session
    prefix = os.environ.get("LAKE_PREFIX", "")      # 시험이 자기 경로 아래만 쓰게 한다
    main(spark, lambda bucket, path: f"s3://{bucket}/{prefix}{path}", os.environ["STUDENT_KEY_SECRET"], json.loads(sys.argv[1]))
    spark.stop()
