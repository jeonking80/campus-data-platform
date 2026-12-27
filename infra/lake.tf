# 정제(Glue)와 조회(Athena)
resource "aws_glue_job" "refine" {
  name              = "${var.name}-refine"
  role_arn          = aws_iam_role.this["refiner"].arn
  glue_version      = "5.0" # 로컬에서 시험한 이미지와 같다
  worker_type       = "G.1X"
  number_of_workers = 2
  timeout           = 30
  max_retries       = 0 # 다시 할지는 파이프라인이 정한다
  execution_property { max_concurrent_runs = 1 }
  command {
    script_location = "s3://${aws_s3_bucket.this["artifacts"].bucket}/${var.image_tag}/refine_job.py"
    python_version  = "3"
  }
  default_arguments = {
    "--extra-py-files"         = "s3://${aws_s3_bucket.this["artifacts"].bucket}/${var.image_tag}/pipeline.zip"
    "--custom-logGroup-prefix" = local.glue_logs
    "--secret-id"              = aws_secretsmanager_secret.this["refiner"].name
  }
}

resource "aws_glue_catalog_database" "refined" {
  name = replace("${var.name}_refined", "-", "_")
}

# 정제한 표. 열은 tables.json에 있고 실제 정제 결과와 같은지 tests/refine/test_catalog.py가 본다.
# 경로를 표의 설정으로 계산하므로 실행할 때마다 파티션을 등록하지 않는다. 어느 실행의 결과를 읽을지 조회할 때 반드시 적어야 한다.
resource "aws_glue_catalog_table" "refined" {
  for_each      = jsondecode(file("${path.module}/tables.json"))
  database_name = aws_glue_catalog_database.refined.name
  name          = each.key
  table_type    = "EXTERNAL_TABLE"
  parameters = {
    classification              = "parquet"
    "projection.enabled"        = "true"
    "projection.univ.type"      = "injected"
    "projection.as_of.type"     = "injected"
    "projection.run.type"       = "injected"
    "storage.location.template" = "s3://${aws_s3_bucket.this["lake-refined"].bucket}/${each.key}/univ=$${univ}/as_of=$${as_of}/run=$${run}/" # 끝의 /가 없으면 Athena가 폴더로 보지 않을 수 있다
  }
  dynamic "partition_keys" {
    for_each = ["univ", "as_of", "run"]
    content {
      name = partition_keys.value
      type = "string"
    }
  }
  storage_descriptor {
    location      = "s3://${aws_s3_bucket.this["lake-refined"].bucket}/${each.key}/"
    input_format  = "org.apache.hadoop.hive.ql.io.parquet.MapredParquetInputFormat"
    output_format = "org.apache.hadoop.hive.ql.io.parquet.MapredParquetOutputFormat"
    ser_de_info { serialization_library = "org.apache.hadoop.hive.ql.io.parquet.serde.ParquetHiveSerDe" }
    dynamic "columns" {
      for_each = each.value
      content {
        name = columns.value[0]
        type = columns.value[1]
      }
    }
  }
}

resource "aws_athena_workgroup" "analysis" {
  name = "${var.name}-analysis"
  configuration {
    enforce_workgroup_configuration = true
    bytes_scanned_cutoff_per_query  = 1073741824 # 1GB. 실수로 큰 조회를 해도 비용이 커지지 않게 한다
    engine_version { selected_engine_version = "Athena engine version 3" }
    result_configuration {
      output_location = "s3://${aws_s3_bucket.this["athena-results"].bucket}/"
      encryption_configuration { encryption_option = "SSE_S3" }
    }
  }
}
