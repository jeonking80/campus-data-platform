"""DuckDB로 S3 저장소를 읽고 쓰는 연결"""
import gzip
import shutil
import tempfile
import urllib.request
from pathlib import Path

import duckdb

EXTENSION_URL = "https://extensions.duckdb.org/{version}/{platform}/httpfs.duckdb_extension.gz"


def install_httpfs(con):
    """S3 확장을 https로 받아 설치한다. DuckDB의 기본 설치는 http를 쓴다. 서명은 설치할 때 DuckDB가 검사한다"""
    if con.execute("select installed from duckdb_extensions() where extension_name = 'httpfs'").fetchone()[0]:
        return
    version = con.execute("select library_version from pragma_version()").fetchone()[0]
    platform = con.execute("select platform from pragma_platform()").fetchone()[0]
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "httpfs.duckdb_extension"
        # 배포 서버가 파이썬의 기본 User-Agent를 거부하므로 이름을 지정한다
        request = urllib.request.Request(EXTENSION_URL.format(version=version, platform=platform),
                                         headers={"User-Agent": "extension-installer/1.0"})
        with urllib.request.urlopen(request, timeout=60) as r:
            with gzip.open(r) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
        con.execute("install '{}'".format(str(target).replace("'", "''")))


def connect(endpoint, access_key, secret_key):
    """endpoint: '127.0.0.1:8333'처럼 프로토콜 없이 적은 주소"""
    con = duckdb.connect()
    install_httpfs(con)
    con.execute("load httpfs")
    con.execute("set timezone = 'Asia/Seoul'")
    con.execute("""create secret lake (type s3, key_id $k, secret $s, endpoint $e, region 'us-east-1',
                   url_style 'path', use_ssl false)""", {"k": access_key, "s": secret_key, "e": endpoint})
    return con
