"""구성안의 Athena 표(infra/tables.json)가 실제로 정제한 파일의 열과 같은지. 정제 표가 늘거나 열이 바뀌면 실패한다"""
import json
from pathlib import Path

from lab import Lab
from pipeline.runner import DEPENDS

TABLES = Path(__file__).resolve().parents[2] / "infra" / "tables.json"


def test_catalog_matches_refined_files(spark, tmp_path):
    lab = Lab(spark, tmp_path)
    for source in DEPENDS:
        lab.run(source)                 # 비어 있어도 열은 모두 있다
    found = {}
    for folder in (tmp_path / "lake-refined").iterdir():
        if folder.name != "row_state":  # 재처리가 쓰는 상태. 조회하지 않는다
            (run,) = folder.glob("univ=*/as_of=*/run=*")
            found[folder.name] = [[f.name, f.dataType.simpleString()] for f in spark.read.parquet(f"file://{run}").schema]
    assert found == json.loads(TABLES.read_text(encoding="utf-8"))
