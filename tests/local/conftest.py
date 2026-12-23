"""로컬 Docker가 필요한 시험의 공통 준비. 실행: docker compose up -d --wait 후 uv run pytest tests/local"""
import os
from pathlib import Path

import boto3
import pytest
from botocore.config import Config
from botocore.exceptions import ClientError

ROOT = Path(__file__).resolve().parents[2]
BUCKETS = ("lake-raw", "lake-quarantine", "lake-refined", "lake-pii")


def load_env():
    return dict(line.split("=", 1) for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines() if "=" in line)


ENV = {**load_env(), **{k: v for k, v in os.environ.items() if k.endswith("_PORT")}}
S3_PORT = ENV.get("S3_PORT", "8333")


def s3_client(identity):
    return boto3.client(
        "s3", endpoint_url=f"http://127.0.0.1:{S3_PORT}", region_name="us-east-1",
        aws_access_key_id=ENV[f"S3_{identity}_ACCESS_KEY"], aws_secret_access_key=ENV[f"S3_{identity}_SECRET_KEY"],
        config=Config(s3={"addressing_style": "path"}, retries={"max_attempts": 1}))


def error_code(call, **kwargs):
    """요청이 거부된 이유. 성공하면 None"""
    try:
        call(**kwargs)
    except ClientError as e:
        return e.response["Error"]["Code"]
    return None


@pytest.fixture(scope="session")
def admin():
    client = s3_client("ADMIN")
    existing = {b["Name"] for b in client.list_buckets()["Buckets"]}
    for bucket in BUCKETS:
        if bucket not in existing:
            client.create_bucket(Bucket=bucket)
    return client


@pytest.fixture
def prefix(admin, request):
    """시험마다 따로 쓰는 경로. 끝나면 그 경로만 지운다"""
    path = f"_test/{request.node.name}-{os.urandom(4).hex()}/"
    yield path
    for bucket in BUCKETS:
        for page in admin.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=path):
            for obj in page.get("Contents", []):
                admin.delete_object(Bucket=bucket, Key=obj["Key"])
