#!/usr/bin/env bash
# Glue 이미지 안에서 PySpark 작업을 실행한다. 저장소 접속 설정을 한곳에 모은다.
set -euo pipefail
export PYTHONPATH="/work:${PYTHONPATH:-}"      # pipeline 폴더를 파이썬 작업자도 찾게 한다
# spark-submit은 표준 입력을 작업에 넘기지 않으므로 파이프로 이어 준다. 표준 입력을 쓰는 작업은 이 파이프를 읽는다
mkfifo /tmp/stdin
exec 3<&0
cat <&3 >/tmp/stdin &
# 표가 작아 실행 중에 계획을 다시 세우는 기능(adaptive)은 오히려 느리다
exec spark-submit --master "local[2]" --driver-memory "${SPARK_MEMORY:-2g}" \
  --conf spark.sql.session.timeZone=Asia/Seoul \
  --conf spark.sql.parquet.outputTimestampType=TIMESTAMP_MICROS \
  --conf spark.sql.sources.partitionColumnTypeInference.enabled=false \
  --conf spark.sql.shuffle.partitions=4 \
  --conf spark.sql.adaptive.enabled=false \
  --conf spark.ui.enabled=false \
  --conf spark.hadoop.fs.s3.impl=org.apache.hadoop.fs.s3a.S3AFileSystem \
  --conf spark.hadoop.fs.s3a.endpoint="$S3_ENDPOINT" \
  --conf spark.hadoop.fs.s3a.path.style.access=true \
  --conf spark.hadoop.fs.s3a.connection.ssl.enabled=false \
  --conf spark.hadoop.fs.s3a.aws.credentials.provider=com.amazonaws.auth.EnvironmentVariableCredentialsProvider \
  "$@"
