# TF-02, TF-03: 모의 공급자로 구성안 전체를 만들어 보고 규칙을 검사한다. AWS에 접속하지 않으므로 로그인 정보가 필요 없다.
mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "111122223333" }
  }
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::111122223333:role/mock" }
  }
  mock_resource "aws_ecs_task_definition" {
    defaults = { arn = "arn:aws:ecs:ap-northeast-2:111122223333:task-definition/mock:1", arn_without_revision = "arn:aws:ecs:ap-northeast-2:111122223333:task-definition/mock" }
  }
  mock_resource "aws_ecs_cluster" {
    defaults = { arn = "arn:aws:ecs:ap-northeast-2:111122223333:cluster/mock" }
  }
  mock_resource "aws_lb" {
    defaults = { arn = "arn:aws:elasticloadbalancing:ap-northeast-2:111122223333:loadbalancer/app/mock/1" }
  }
  mock_resource "aws_lb_target_group" {
    defaults = { arn = "arn:aws:elasticloadbalancing:ap-northeast-2:111122223333:targetgroup/mock/1" }
  }
}

variables {
  domain          = "campus.example.com"
  certificate_arn = "arn:aws:acm:ap-northeast-2:111122223333:certificate/mock"
  image_tag       = "0123abc"
}

run "design" {
  # ── 저장소 ──
  assert {
    condition = alltrue([for names in [keys(aws_s3_bucket_public_access_block.this), keys(aws_s3_bucket_server_side_encryption_configuration.this),
    keys(aws_s3_bucket_ownership_controls.this), keys(aws_s3_bucket_policy.https_only)] : names == keys(aws_s3_bucket.this)])
    error_message = "비공개나 암호화 설정이 없는 버킷이 있습니다"
  }
  assert {
    condition     = alltrue(flatten([for b in aws_s3_bucket_public_access_block.this : [b.block_public_acls, b.block_public_policy, b.ignore_public_acls, b.restrict_public_buckets]]))
    error_message = "공개될 수 있는 버킷이 있습니다"
  }
  assert {
    condition     = alltrue([for b in aws_s3_bucket_server_side_encryption_configuration.this : one(one(b.rule).apply_server_side_encryption_by_default).sse_algorithm == "AES256"])
    error_message = "암호화하지 않는 버킷이 있습니다"
  }
  assert {
    condition = jsonencode({ for name, b in aws_s3_bucket_lifecycle_configuration.this : name => { for r in b.rule : one(r.filter).prefix => one(r.expiration).days if r.status == "Enabled" && length(r.expiration) > 0 } }) == jsonencode({
      lake-raw = { "" = 90 }, lake-quarantine = { "" = 90 }, lake-pii = { "student/" = 7, "state/" = 90 }, athena-results = { "" = 1 }, lake-refined = {}, artifacts = {}
    })
    error_message = "보관 기간이 데이터 설계서와 다릅니다"
  }
  assert {
    condition = alltrue([for name in keys(aws_s3_bucket.this) :
    anytrue([for r in aws_s3_bucket_lifecycle_configuration.this[name].rule : length(r.abort_incomplete_multipart_upload) > 0 && one(r.filter).prefix == ""])])
    error_message = "올리다 만 조각을 지우지 않는 버킷이 있습니다"
  }

  # ── 권한 ──
  assert {
    condition     = keys(aws_iam_role_policy.this) == keys(aws_iam_role.this)
    error_message = "정책이 없는 역할이 있습니다"
  }
  assert {
    condition = alltrue([for s in flatten([for p in concat(values(aws_iam_role_policy.this)[*].policy, [aws_iam_policy.analyst.policy]) : jsondecode(p).Statement]) :
      s.Effect == "Allow" && length(s.Resource) > 0 && !anytrue([for a in s.Action : strcontains(a, "*")]) && (!contains(s.Resource, "*") || join(",", s.Action) == "ecr:GetAuthorizationToken")
    ])
    error_message = "모든 동작이나 모든 자원을 허용하는 권한이 있습니다"
  }
  assert { # 역할마다 읽고 쓸 수 있는 버킷. scripts/init_env.py의 접근 키와 같은 구분이다
    condition = jsonencode({ for who, p in merge(aws_iam_role_policy.this, { analyst = aws_iam_policy.analyst }) : who => join(" ", sort(distinct(flatten([
      for s in jsondecode(p.policy).Statement : [for a in s.Action : [for r in s.Resource : "${trimprefix(a, "s3:")}:${split("/", trimprefix(r, "arn:aws:s3:::campus-data-platform-"))[0]}"] if endswith(a, "Object")]
      ])))) }) == jsonencode({
      analyst        = "GetObject:athena-results GetObject:lake-refined PutObject:athena-results"
      collector      = "GetObject:lake-raw PutObject:lake-raw"
      refiner        = "DeleteObject:lake-pii DeleteObject:lake-quarantine DeleteObject:lake-refined GetObject:artifacts GetObject:lake-pii GetObject:lake-quarantine GetObject:lake-raw GetObject:lake-refined PutObject:lake-pii PutObject:lake-quarantine PutObject:lake-refined"
      aggregator     = "GetObject:lake-refined"
      publisher      = "GetObject:lake-pii GetObject:lake-quarantine GetObject:lake-refined"
      pipeline       = ""
      web-start      = ""
      pipeline-start = ""
      scheduler      = ""
    })
    error_message = "저장소 권한이 데이터 설계서 5장과 다릅니다"
  }
  assert {
    condition = alltrue([for r in aws_iam_role.this : alltrue([for s in jsondecode(r.assume_role_policy).Statement :
      try(s.Condition.StringEquals["aws:SourceAccount"] == "111122223333" && endswith(s.Principal.Service, ".amazonaws.com"),
    s.Principal.AWS == "arn:aws:iam::111122223333:root" && s.Condition.ArnEquals["aws:PrincipalArn"] == "arn:aws:iam::111122223333:role/campus-data-platform-pipeline")])])
    error_message = "이 계정의 서비스나 파이프라인이 아니어도 맡을 수 있는 역할이 있습니다"
  }

  assert {
    condition = contains(flatten([for s in jsondecode(aws_iam_policy.analyst.policy).Statement : s.Action]), "athena:GetWorkGroup") && alltrue([
      for s in flatten([for p in concat(values(aws_iam_role_policy.this)[*].policy, [aws_iam_policy.analyst.policy]) : jsondecode(p).Statement]) :
      contains(s.Action, "s3:AbortMultipartUpload") if contains(s.Action, "s3:PutObject")
    ])
    error_message = "조회나 큰 파일 쓰기에 필요한 권한이 빠졌습니다"
  }

  # ── 기록 ──
  assert {
    condition     = alltrue([for g in aws_cloudwatch_log_group.this : g.retention_in_days == 90])
    error_message = "보관 기간이 없는 로그가 있습니다"
  }
  assert { # 컨테이너와 Glue가 쓰는 로그 그룹이 모두 위에서 보관 기간을 정한 것인지
    condition = length(setsubtract(concat(
      [for t in aws_ecs_task_definition.this : jsondecode(t.container_definitions)[0].logConfiguration.options.awslogs-group],
      [for kind in ["output", "error"] : "${aws_glue_job.refine.default_arguments["--custom-logGroup-prefix"]}/${kind}"],
    ), values(aws_cloudwatch_log_group.this)[*].name)) == 0
    error_message = "보관 기간을 정하지 않은 로그 그룹에 기록합니다"
  }

  # ── 컨테이너와 접속 ──
  assert {
    condition     = alltrue([for t in aws_ecs_task_definition.this : alltrue([for c in jsondecode(t.container_definitions) : c.readonlyRootFilesystem && endswith(c.image, ":0123abc")])])
    error_message = "자기 파일을 바꿀 수 있는 컨테이너가 있거나 이미지의 태그가 다릅니다"
  }
  assert { # 비밀값은 Secrets Manager에서 가져온다
    condition     = alltrue([for t in aws_ecs_task_definition.this : alltrue([for c in jsondecode(t.container_definitions) : alltrue([for e in c.environment : !can(regex("PASSWORD|SECRET|TOKEN|DATABASE_URL", e.name))])])])
    error_message = "비밀값을 환경 변수에 그대로 적었습니다"
  }
  assert {
    condition = !one(aws_ecs_service.web.network_configuration).assign_public_ip && alltrue([
      for used in [one(aws_ecs_service.web.network_configuration).subnets, one(one(one(aws_scheduler_schedule.daily.target).ecs_parameters).network_configuration).subnets] :
      length(setsubtract(used, aws_subnet.private[*].id)) == 0
    ])
    error_message = "컨테이너가 외부에서 닿는 곳에 있습니다"
  }
  assert {
    condition     = one(aws_lb_listener.http.default_action).type == "redirect" && aws_lb_listener.https.certificate_arn == var.certificate_arn && one(aws_lb_target_group.web.health_check).path == "/health"
    error_message = "https로만 접속하게 하고 /health로 상태를 확인해야 합니다"
  }

  # ── 정제와 예약 실행 ──
  assert {
    condition     = aws_glue_job.refine.glue_version == "5.0" && one(aws_glue_job.refine.execution_property).max_concurrent_runs == 1
    error_message = "시험한 Glue 버전과 다르거나 정제가 겹쳐 실행될 수 있습니다"
  }
  assert {
    condition     = aws_glue_catalog_table.refined["student"].parameters["storage.location.template"] == "s3://campus-data-platform-lake-refined/student/univ=$${univ}/as_of=$${as_of}/run=$${run}/"
    error_message = "Athena가 읽는 경로가 정제 작업이 쓰는 경로와 다릅니다"
  }
  assert {
    condition     = aws_scheduler_schedule.daily.schedule_expression_timezone == "Asia/Seoul" && join(" ", jsondecode(aws_ecs_task_definition.this["pipeline"].container_definitions)[0].command) == "daily"
    error_message = "한국 시간으로 하루치를 실행해야 합니다"
  }
}
