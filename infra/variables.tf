variable "name" {
  description = "자원 이름의 앞부분. S3 버킷의 이름은 전 세계에서 겹치지 않아야 하므로 옮길 때 정한다"
  type        = string
  default     = "campus-data-platform"
  validation {
    condition     = length(var.name) <= 28 # 로드 밸런서의 이름 "<name>-web"은 32자까지다
    error_message = "name은 28자까지 쓸 수 있습니다"
  }
}

variable "region" {
  description = "학생의 개인정보를 국외로 옮기지 않도록 서울을 쓴다"
  type        = string
  default     = "ap-northeast-2"
}

variable "zones" {
  description = "가용 영역. 로드 밸런서에 2개 이상이 필요하다"
  type        = list(string)
  default     = ["ap-northeast-2a", "ap-northeast-2c"]
}

variable "domain" {
  description = "화면의 주소"
  type        = string
}

variable "certificate_arn" {
  description = "domain의 ACM 인증서"
  type        = string
}

variable "image_tag" {
  description = "두 이미지의 태그. 커밋을 쓴다. 같은 태그로 다시 올릴 수 없다"
  type        = string
}

variable "daily_at" {
  description = "하루치를 수집하고 게시할 시각 (한국 시간)"
  type        = string
  default     = "cron(0 2 * * ? *)"
}

variable "log_days" {
  description = "실행 기록을 보관할 날"
  type        = number
  default     = 90
}
