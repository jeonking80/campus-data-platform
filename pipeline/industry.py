"""화면에서 올린 산학협력 실적 엑셀을 받는다. 형식을 검사하고 통과한 파일만 수집할 폴더에 둔다. 웹 서버가 실행하며, 파일은 표준 입력으로 받는다.
  uv run python -m pipeline.industry --univ GAON --inbox .local/inbox < 실적.xlsx
행마다의 검사(없는 학번, 중복 등)와 적재는 다음 run이 한다"""
import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

from . import settings
from .sources import MAX_EXCEL, SourceRejected, industry_path, parse_industry


def submit(body, code, inbox):
    """{표: 행 수}. 거부하면 폴더에 있던 파일은 그대로다"""
    rows = {name: len(found) for name, found in parse_industry(body).rows.items()}
    path = industry_path(inbox, code)
    path.parent.mkdir(parents=True, exist_ok=True)
    # 수집이 쓰다 만 파일을 읽지 않도록 다 쓴 뒤에 바꾼다
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        written = Path(folder) / path.name
        written.write_bytes(body)
        os.replace(written, path)
    return rows


def main():
    univs = settings.universities()
    parser = argparse.ArgumentParser(prog="python -m pipeline.industry")
    parser.add_argument("--univ", choices=univs, required=True)
    parser.add_argument("--inbox", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = {"rows": submit(sys.stdin.buffer.read(MAX_EXCEL + 1), args.univ, args.inbox)}
    except SourceRejected as e:
        result = {"rejected": str(e)}
    print(json.dumps(result))


if __name__ == "__main__":
    main()
