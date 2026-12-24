"""저장소의 접근 키별 권한과 덮어쓰기 방지"""
import pytest

from conftest import BUCKETS, error_code, s3_client

pytestmark = pytest.mark.local
READ = {"COLLECTOR": {"lake-raw"}, "REFINER": set(BUCKETS), "AGGREGATOR": {"lake-refined"}, "PUBLISHER": set(BUCKETS) - {"lake-raw"}}
WRITE = {"COLLECTOR": {"lake-raw"}, "REFINER": set(BUCKETS) - {"lake-raw"}, "AGGREGATOR": set(), "PUBLISHER": set()}


@pytest.mark.parametrize("identity", READ)
def test_bucket_permissions(admin, prefix, identity):
    client = s3_client(identity)
    for bucket in BUCKETS:
        admin.put_object(Bucket=bucket, Key=prefix + "seed", Body=b"x")
    readable = {b for b in BUCKETS if error_code(client.get_object, Bucket=b, Key=prefix + "seed") is None}
    listable = {b for b in BUCKETS if error_code(client.list_objects_v2, Bucket=b, Prefix=prefix) is None}
    writable = {b for b in BUCKETS if error_code(client.put_object, Bucket=b, Key=prefix + identity, Body=b"x") is None}
    deletable = {b for b in BUCKETS if error_code(client.delete_object, Bucket=b, Key=prefix + "seed") is None}
    assert (readable, listable, writable, deletable) == (READ[identity], READ[identity], WRITE[identity], WRITE[identity])


def test_unknown_key_is_rejected(admin, prefix):
    import boto3
    from conftest import S3_PORT
    client = boto3.client("s3", endpoint_url=f"http://127.0.0.1:{S3_PORT}", region_name="us-east-1",
                          aws_access_key_id="unknown", aws_secret_access_key="unknown")
    assert error_code(client.list_objects_v2, Bucket="lake-refined") == "InvalidAccessKeyId"


def test_raw_is_not_overwritten(admin, prefix):
    """COL-11: 저장된 원본은 조건부 쓰기로 덮어쓰기를 막는다.
    조건을 빼면 수집기의 키로 덮어쓸 수 있으므로, 수집기는 이 조건을 넣는 함수 하나로만 저장해야 한다"""
    client, key = s3_client("COLLECTOR"), prefix + "part.parquet"
    client.put_object(Bucket="lake-raw", Key=key, Body=b"first", IfNoneMatch="*")
    assert error_code(client.put_object, Bucket="lake-raw", Key=key, Body=b"second", IfNoneMatch="*") == "PreconditionFailed"
    assert client.get_object(Bucket="lake-raw", Key=key)["Body"].read() == b"first"
