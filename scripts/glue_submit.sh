#!/usr/bin/env bash
# Glue 이미지 안에서 PySpark 작업을 실행한다. 저장소 접속 설정을 한곳에 모은다.
set -euo pipefail
exec spark-submit --master "local[2]" --driver-memory "${SPARK_MEMORY:-2g}" \
  --conf spark.sql.session.timeZone=Asia/Seoul \
  --conf spark.sql.parquet.outputTimestampType=TIMESTAMP_MICROS \
  --conf spark.sql.sources.partitionColumnTypeInference.enabled=false \
  --conf spark.sql.shuffle.partitions=8 \
  --conf spark.ui.enabled=false \
  --conf spark.hadoop.fs.s3.impl=org.apache.hadoop.fs.s3a.S3AFileSystem \
  --conf spark.hadoop.fs.s3a.endpoint="$S3_ENDPOINT" \
  --conf spark.hadoop.fs.s3a.path.style.access=true \
  --conf spark.hadoop.fs.s3a.connection.ssl.enabled=false \
  --conf spark.hadoop.fs.s3a.aws.credentials.provider=com.amazonaws.auth.EnvironmentVariableCredentialsProvider \
  "$@"
