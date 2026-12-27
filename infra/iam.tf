# 권한. 역할과 정책을 모두 이 목록으로 만들어 tests/design.tftest.hcl이 빠짐없이 검사한다.
locals {
  read    = ["s3:GetObject"]
  write   = ["s3:GetObject", "s3:PutObject", "s3:AbortMultipartUpload", "s3:ListMultipartUploadParts"] # 뒤의 둘은 큰 파일을 나눠 올릴 때 쓴다
  replace = concat(local.write, ["s3:DeleteObject"])                                                   # 정제 작업은 임시 파일을 쓰고 지운다

  # 버킷마다 할 수 있는 일. 로컬 저장소의 접근 키와 같다 (scripts/init_env.py, 데이터 설계서 5장)
  lake_access = {
    collector  = { lake-raw = local.write }
    refiner    = { lake-raw = local.read, lake-quarantine = local.replace, lake-refined = local.replace, lake-pii = local.replace, artifacts = local.read }
    aggregator = { lake-refined = local.read }
    publisher  = { lake-quarantine = local.read, lake-refined = local.read, lake-pii = local.read }
    analyst    = { lake-refined = local.read, athena-results = local.write }
  }
  lake_statements = { for who, buckets in local.lake_access : who => concat(
    [{ Effect = "Allow", Action = ["s3:ListBucket", "s3:GetBucketLocation"], Resource = [for b in keys(buckets) : local.bucket_arns[b]] }],
    [for b, actions in buckets : { Effect = "Allow", Action = actions, Resource = ["${local.bucket_arns[b]}/*"] }]
  ) }

  # 컨테이너를 띄우는 데 필요한 것. 컨테이너 안의 코드는 이 권한을 쓸 수 없다
  start_statements = { for who in keys(local.containers) : "${who}-start" => [
    { Effect = "Allow", Action = ["ecr:GetAuthorizationToken"], Resource = ["*"] }, # AWS가 대상을 좁힐 수 없게 한 유일한 동작
    { Effect = "Allow", Action = ["ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"], Resource = [aws_ecr_repository.this[who].arn] },
    { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = ["${aws_cloudwatch_log_group.this[who].arn}:*"] },
    { Effect = "Allow", Action = ["secretsmanager:GetSecretValue"], Resource = [aws_secretsmanager_secret.this[who].arn] },
  ] }

  policies = merge(local.start_statements, {
    collector  = local.lake_statements.collector
    aggregator = local.lake_statements.aggregator
    publisher  = local.lake_statements.publisher
    refiner = concat(local.lake_statements.refiner, [
      { Effect = "Allow", Action = ["secretsmanager:GetSecretValue"], Resource = [aws_secretsmanager_secret.this["refiner"].arn] },
      { Effect = "Allow", Action = ["logs:CreateLogStream", "logs:PutLogEvents"], Resource = [for g in ["glue-output", "glue-error"] : "${aws_cloudwatch_log_group.this[g].arn}:*"] },
      { Effect = "Allow", Action = ["logs:CreateLogGroup"], Resource = [for g in ["glue-output", "glue-error"] : aws_cloudwatch_log_group.this[g].arn] }, # 이미 있어도 Glue가 시작할 때 요구할 수 있다
    ])
    # 파이프라인은 저장소를 직접 읽지 못하고, 일마다 맞는 역할로 바꿔 쓴다. 로컬에서 접근 키를 나눠 쓰는 것과 같다
    pipeline = [
      { Effect = "Allow", Action = ["sts:AssumeRole"], Resource = [for who in local.assumed : "arn:aws:iam::${local.account}:role/${var.name}-${who}"] },
      { Effect = "Allow", Action = ["glue:StartJobRun", "glue:GetJobRun", "glue:BatchStopJobRun"], Resource = [aws_glue_job.refine.arn] },
    ]
    scheduler = [
      { Effect = "Allow", Action = ["ecs:RunTask"], Resource = ["${aws_ecs_task_definition.this["pipeline"].arn_without_revision}:*"], Condition = { ArnEquals = { "ecs:cluster" = aws_ecs_cluster.main.arn } } },
      { Effect = "Allow", Action = ["iam:PassRole"], Resource = [for who in ["pipeline", "pipeline-start"] : aws_iam_role.this[who].arn], Condition = { StringEquals = { "iam:PassedToService" = "ecs-tasks.amazonaws.com" } } },
    ]
  })

  assumed = ["collector", "aggregator", "publisher"]
  services = {
    web-start      = "ecs-tasks.amazonaws.com"
    pipeline-start = "ecs-tasks.amazonaws.com"
    pipeline       = "ecs-tasks.amazonaws.com"
    refiner        = "glue.amazonaws.com"
    scheduler      = "scheduler.amazonaws.com"
  }
  # 이 계정의 서비스와 파이프라인만 역할을 맡을 수 있다. 아직 없는 역할은 Principal에 적을 수 없어 조건으로 정한다
  trust = merge(
    { for who, service in local.services : who => { Effect = "Allow", Principal = { Service = service }, Action = "sts:AssumeRole", Condition = { StringEquals = { "aws:SourceAccount" = local.account } } } },
    { for who in local.assumed : who => { Effect = "Allow", Principal = { AWS = "arn:aws:iam::${local.account}:root" }, Action = "sts:AssumeRole", Condition = { ArnEquals = { "aws:PrincipalArn" = "arn:aws:iam::${local.account}:role/${var.name}-pipeline" } } } }
  )
}

resource "aws_iam_role" "this" {
  for_each           = local.trust
  name               = "${var.name}-${each.key}"
  assume_role_policy = jsonencode({ Version = "2012-10-17", Statement = [each.value] })
}

resource "aws_iam_role_policy" "this" {
  for_each = local.policies
  name     = "access"
  role     = aws_iam_role.this[each.key].name
  policy   = jsonencode({ Version = "2012-10-17", Statement = each.value })
}

# 분석하는 사람에게 붙인다. 가명 처리한 표만 볼 수 있다
resource "aws_iam_policy" "analyst" {
  name = "${var.name}-analyst"
  policy = jsonencode({ Version = "2012-10-17", Statement = concat(local.lake_statements.analyst, [
    { Effect = "Allow", Action = ["athena:StartQueryExecution", "athena:GetQueryExecution", "athena:GetQueryResults", "athena:StopQueryExecution", "athena:GetWorkGroup"], Resource = [aws_athena_workgroup.analysis.arn] },
    { Effect = "Allow", Action = ["glue:GetDatabase", "glue:GetTable", "glue:GetTables"], Resource = concat(
    ["arn:aws:glue:${var.region}:${local.account}:catalog", aws_glue_catalog_database.refined.arn], [for t in aws_glue_catalog_table.refined : t.arn]) },
  ]) })
}
