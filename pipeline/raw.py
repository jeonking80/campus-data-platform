"""lake-raw에 원본을 저장한다. 한 번 쓴 파일은 덮어쓰지 않는다. 저장은 반드시 이 모듈의 put으로만 한다."""
import hashlib
import io
import json

import pyarrow as pa
import pyarrow.parquet as pq

BUCKET = "lake-raw"
ROW_NO = "_row_no"


def prefix(source, univ, as_of, run_id):
    return f"{source}/univ={univ}/as_of={as_of.isoformat()}/run={run_id}/"


def parquet(columns, rows):
    """행 번호를 빼고 모두 문자열이다. 행이 없어도 열은 남긴다"""
    values = list(zip(*rows)) or [()] * len(columns)
    schema = pa.schema([(c, pa.int64() if c == ROW_NO else pa.string()) for c in columns])
    out = io.BytesIO()
    pq.write_table(pa.table([pa.array(v, f.type) for v, f in zip(values, schema)], schema=schema), out)
    return out.getvalue()


class RawRun:
    """실행 1회가 쓰는 폴더. manifest.json은 마지막에 쓰므로, 있으면 원본이 모두 저장된 것이다"""

    def __init__(self, client, source, univ, as_of, run_id):
        self.client, self.prefix, self.files = client, prefix(source, univ, as_of, run_id), {}

    def put(self, name, body, **info):
        # 같은 이름이 있으면 저장소가 거부한다
        self.client.put_object(Bucket=BUCKET, Key=self.prefix + name, Body=body, IfNoneMatch="*")
        self.files[name] = {"sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body), **info}

    def put_table(self, name, columns, rows):
        self.put(f"{name}.parquet", parquet(columns, rows), rows=len(rows))

    def finish(self, **info):
        files = dict(self.files)
        self.put("manifest.json", json.dumps({**info, "files": files}, ensure_ascii=False, indent=1, default=str).encode())
        return files
