# 화면과 파이프라인의 컨테이너
locals {
  glue_logs = "/${var.name}/refine"
  log_groups = {
    web          = "/${var.name}/web"
    pipeline     = "/${var.name}/pipeline"
    glue-output  = "${local.glue_logs}/output" # Glue 5.0이 --custom-logGroup-prefix 아래에 쓰는 이름
    glue-error   = "${local.glue_logs}/error"
    ecs-insights = "/aws/ecs/containerinsights/${var.name}/performance"
  }
  # 비밀값의 자리만 만든다. 값은 사람이 콘솔에서 넣어 코드와 Terraform의 상태 파일에 남지 않게 한다
  secrets = {
    web = ["DATABASE_URL", "SESSION_SECRET"]
    pipeline = ["ORACLE_READER_PASSWORD", "LMS_READER_PASSWORD", "CAREER_API_GAON_PASSWORD", "CAREER_API_NURI_PASSWORD", "OPS_PASSWORD",
    "PUBLISHER_PASSWORD"]
    refiner = ["STUDENT_KEY_SECRET"]
  }
  containers = {
    web      = { cpu = 512, memory = 1024, command = null, ports = [{ containerPort = 3000, protocol = "tcp" }], environment = [{ name = "APP_URL", value = "https://${var.domain}" }] }
    pipeline = { cpu = 1024, memory = 4096, command = ["daily"], ports = [], environment = [] }
  }
}

resource "aws_cloudwatch_log_group" "this" {
  for_each          = local.log_groups
  name              = each.value
  retention_in_days = var.log_days
}

resource "aws_secretsmanager_secret" "this" {
  for_each = local.secrets
  name     = "${var.name}/${each.key}"
}

resource "aws_ecr_repository" "this" {
  for_each             = local.containers
  name                 = "${var.name}/${each.key}"
  image_tag_mutability = "IMMUTABLE"
  image_scanning_configuration { scan_on_push = true }
}

resource "aws_ecs_cluster" "main" {
  name = var.name
  setting {
    name  = "containerInsights"
    value = "enabled"
  }
  depends_on = [aws_cloudwatch_log_group.this] # 먼저 만들어 두지 않으면 보관 기간이 없는 로그 그룹이 생긴다
}

resource "aws_ecs_task_definition" "this" {
  for_each                 = local.containers
  family                   = "${var.name}-${each.key}"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = each.value.cpu
  memory                   = each.value.memory
  execution_role_arn       = aws_iam_role.this["${each.key}-start"].arn
  task_role_arn            = each.key == "pipeline" ? aws_iam_role.this["pipeline"].arn : null # 화면은 AWS를 쓰지 않는다
  volume { name = "tmp" }
  container_definitions = jsonencode([{
    name                   = each.key
    image                  = "${aws_ecr_repository.this[each.key].repository_url}:${var.image_tag}"
    essential              = true
    command                = each.value.command
    portMappings           = each.value.ports
    environment            = each.value.environment
    secrets                = [for key in local.secrets[each.key] : { name = key, valueFrom = "${aws_secretsmanager_secret.this[each.key].arn}:${key}::" }]
    readonlyRootFilesystem = true # 이미지의 계정은 관리자가 아니고, /tmp에만 쓴다
    mountPoints            = [{ sourceVolume = "tmp", containerPath = "/tmp" }]
    linuxParameters        = { initProcessEnabled = true }
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.this[each.key].name
        awslogs-region        = var.region
        awslogs-stream-prefix = each.key
      }
    }
  }])
}

resource "aws_lb" "web" {
  name                       = "${var.name}-web"
  load_balancer_type         = "application"
  subnets                    = aws_subnet.public[*].id
  security_groups            = [aws_security_group.this["balancer"].id]
  drop_invalid_header_fields = true
  xff_header_processing_mode = "append" # 접속한 주소를 맨 뒤에 적는다. 화면은 맨 뒤의 것만 믿는다
}

resource "aws_lb_target_group" "web" {
  name        = "${var.name}-web"
  vpc_id      = aws_vpc.main.id
  target_type = "ip"
  protocol    = "HTTP"
  port        = 3000
  health_check {
    path    = "/health"
    matcher = "200"
  }
}

resource "aws_lb_listener" "https" {
  load_balancer_arn = aws_lb.web.arn
  protocol          = "HTTPS"
  port              = 443
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"
  certificate_arn   = var.certificate_arn
  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.web.arn
  }
}

resource "aws_lb_listener" "http" {
  load_balancer_arn = aws_lb.web.arn
  protocol          = "HTTP"
  port              = 80
  default_action {
    type = "redirect"
    redirect {
      protocol    = "HTTPS"
      port        = "443"
      status_code = "HTTP_301"
    }
  }
}

resource "aws_ecs_service" "web" {
  name            = "web"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.this["web"].arn
  launch_type     = "FARGATE"
  desired_count   = 2          # 가용 영역마다 하나
  deployment_circuit_breaker { # 새 이미지가 뜨지 않으면 앞의 것으로 되돌린다
    enable   = true
    rollback = true
  }
  network_configuration {
    subnets          = aws_subnet.private[*].id
    security_groups  = [aws_security_group.this["web"].id]
    assign_public_ip = false
  }
  load_balancer {
    target_group_arn = aws_lb_target_group.web.arn
    container_name   = "web"
    container_port   = 3000
  }
  depends_on = [aws_lb_listener.https]
}
