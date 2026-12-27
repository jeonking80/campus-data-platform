# AWS로 옮길 때의 구성안. 실제로 만들지 않고 문법 검사와 모의 시험까지만 한다 (docs/06_cloud-design.md).
terraform {
  required_version = "~> 1.17"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "6.75.0"
    }
  }
}

provider "aws" {
  region = var.region
  default_tags { tags = { Project = var.name } }
}

data "aws_caller_identity" "current" {}

locals {
  account = data.aws_caller_identity.current.account_id
}
