# 저장소. 버킷은 모두 이 목록으로 만들어 아래의 비공개와 암호화 설정에서 빠질 수 없게 한다.
locals {
  buckets = {
    lake-raw        = { "" = 90 } # {앞부분: 보관할 날} (데이터 설계서 8장)
    lake-quarantine = { "" = 90 }
    lake-pii        = { "student/" = 7, "state/" = 90 }
    lake-refined    = {} # '최근 30일과 매월 말일'은 수명 주기로 적을 수 없어 지우는 작업이 따로 필요하다
    athena-results  = { "" = 1 }
    artifacts       = {} # Glue 작업의 코드
  }
  bucket_arns = { for name, b in aws_s3_bucket.this : name => "arn:aws:s3:::${b.bucket}" }
}

resource "aws_s3_bucket" "this" {
  for_each = local.buckets
  bucket   = "${var.name}-${each.key}"
}

resource "aws_s3_bucket_public_access_block" "this" {
  for_each                = aws_s3_bucket.this
  bucket                  = each.value.bucket
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "this" {
  for_each = aws_s3_bucket.this
  bucket   = each.value.bucket
  rule { object_ownership = "BucketOwnerEnforced" }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "this" {
  for_each = aws_s3_bucket.this
  bucket   = each.value.bucket
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "AES256" }
  }
}

resource "aws_s3_bucket_policy" "https_only" {
  for_each = aws_s3_bucket.this
  bucket   = each.value.bucket
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "HttpsOnly"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [local.bucket_arns[each.key], "${local.bucket_arns[each.key]}/*"]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
    }]
  })
  depends_on = [aws_s3_bucket_public_access_block.this]
}

resource "aws_s3_bucket_lifecycle_configuration" "this" {
  for_each = local.buckets
  bucket   = aws_s3_bucket.this[each.key].bucket
  rule { # 올리다 만 조각은 보이지 않게 남아 요금이 나간다
    id     = "abort-uploads"
    status = "Enabled"
    filter { prefix = "" }
    abort_incomplete_multipart_upload { days_after_initiation = 1 }
  }
  dynamic "rule" {
    for_each = each.value
    content {
      id     = "expire-${rule.key == "" ? "all" : trimsuffix(rule.key, "/")}"
      status = "Enabled"
      filter { prefix = rule.key }
      expiration { days = rule.value }
    }
  }
}
