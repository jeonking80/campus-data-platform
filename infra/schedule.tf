# 날마다 파이프라인을 한 번 실행한다. 앞 실행과 겹치는 것은 파이프라인이 운영 DB의 잠금으로 막는다
resource "aws_scheduler_schedule" "daily" {
  name                         = "${var.name}-daily"
  schedule_expression          = var.daily_at
  schedule_expression_timezone = "Asia/Seoul"
  flexible_time_window { mode = "OFF" }
  target {
    arn      = aws_ecs_cluster.main.arn
    role_arn = aws_iam_role.this["scheduler"].arn
    ecs_parameters {
      task_definition_arn = aws_ecs_task_definition.this["pipeline"].arn
      launch_type         = "FARGATE"
      network_configuration {
        subnets          = aws_subnet.private[*].id
        security_groups  = [aws_security_group.this["pipeline"].id]
        assign_public_ip = false
      }
    }
    retry_policy {
      maximum_retry_attempts       = 3 # 컨테이너를 띄우지 못했을 때만. 실행하다 실패한 것은 사람이 확인한다
      maximum_event_age_in_seconds = 3600
    }
  }
}
