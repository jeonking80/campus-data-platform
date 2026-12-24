"""PySpark만 있으면 되는 정제 시험의 준비. 저장소 대신 임시 폴더를 쓴다. Java 17이 필요하다."""
import itertools
import json
from datetime import date, datetime
from pathlib import Path

import pytest

from pipeline import raw, rules
from pipeline.refine import refine
from pipeline.runner import INCREMENTAL
from pipeline.sources import KST, SOURCES

SECRET = "refine-test-secret"
RUN_NUMBER = itertools.count(1)
DAY = date(2026, 12, 23)
SETTINGS = {  # scripts/glue_submit.sh와 같은 설정
    "spark.sql.session.timeZone": "Asia/Seoul", "spark.sql.parquet.outputTimestampType": "TIMESTAMP_MICROS",
    "spark.sql.sources.partitionColumnTypeInference.enabled": "false", "spark.ui.enabled": "false", "spark.sql.adaptive.enabled": "false",
    # 여기부터는 작은 표본을 빨리 처리하기 위한 것으로 결과에는 영향을 주지 않는다
    "spark.sql.shuffle.partitions": "1", "spark.sql.codegen.wholeStage": "false"}


@pytest.fixture(scope="session")
def spark():
    from pyspark.sql import SparkSession
    builder = SparkSession.builder.master("local[2]")
    for name, value in SETTINGS.items():
        builder = builder.config(name, value)
    session = builder.getOrCreate()
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()


class Lab:
    """대학 하나의 저장소. 실행은 모두 승인된 것으로 보고 다음 실행의 '어제'로 쓴다"""
    def __init__(self, spark, folder, univ="GAON"):
        self.spark, self.root, self.univ, self.runs = spark, Path(folder), univ, {}

    def branch(self, *sources):
        """지금까지의 실행 중 일부만 물려받아 따로 이어 가는 저장소"""
        lab = Lab(self.spark, self.root, self.univ)
        lab.runs = {s: list(self.runs[s]) for s in sources}
        return lab

    def lake(self, bucket, path):
        return f"file://{self.root}/{bucket}/{path}"

    def run(self, source, day=DAY, keys=None, key_check=False, accept=True, **tables):
        """tables: {표: [원천 행]}. 적지 않은 표는 비어 있다. keys: {표: [(키, 수정 시각)]}"""
        ref = {"as_of": day.isoformat(), "run_id": f"r{next(RUN_NUMBER)}"}
        folder = self.root / "lake-raw" / rules.folder(source, self.univ, ref)
        folder.mkdir(parents=True)
        for t in SOURCES[source]:
            rows = [(i, *(r.get(c) for c in t.columns)) for i, r in enumerate(tables.get(t.name, []), 1)]
            assert all(set(r) <= set(t.columns) for r in tables.get(t.name, []))
            (folder / f"{t.name}.parquet").write_bytes(raw.parquet((raw.ROW_NO, *t.columns), rows))
            if key_check:
                (folder / f"{t.name}_KEYS.parquet").write_bytes(raw.parquet((*t.keys, t.modified), (keys or {}).get(t.name, [])))
        runs = self.runs.setdefault(source, [])
        previous = next((r for r in reversed(runs) if r["as_of"] < ref["as_of"]), None)
        parents = {s: r[-1] for s, r in self.runs.items() if r and s != source}
        result = refine(self.spark, self.lake, SECRET, {"univ": self.univ, "source": source, **ref, "raw": ref, "full": previous is None or source not in INCREMENTAL, "key_check": key_check, "previous": previous, "parents": parents})
        if accept:
            runs.append(ref)
        return Result(self, source, ref, result)


class Result:
    def __init__(self, lab, source, ref, result):
        self.lab, self.source, self.ref, self.counts, self.graduate_quarantined = lab, source, ref, result["tables"], result["graduate_quarantined"]

    def read(self, bucket, name):
        rows = self.lab.spark.read.parquet(self.lab.lake(bucket, rules.folder(name, self.lab.univ, self.ref))).collect()
        # PySpark는 시각을 이 PC의 시간대로 바꿔 돌려준다. 한국 시간으로 맞춘다
        return [{k: v.astimezone(KST) if isinstance(v, datetime) else v for k, v in r.asDict(recursive=True).items()} for r in rows]

    def valid(self, table):
        return self.read("lake-refined", rules.RULES[table].table)

    def bad(self, table):
        """격리한 행. 원래 값은 풀어서 돌려준다"""
        return [{**r, "raw": json.loads(r["raw"])} for r in self.read("lake-quarantine", f"{self.source}/{table}")]

    def reasons(self, table):
        """{행 번호: 사유}"""
        return {r["row_no"]: r["reason_code"] for r in self.bad(table)}


# ── 원천 행 만들기. 값은 수집기가 저장하는 것처럼 문자열이다 ──────────────────

def student(no, **values):
    return {"STDNT_NO": no, "STDNT_NM": "홍길동", "DEPT_CD": "010   ", "STATUS_CD": "40   ", "GRADE_YR": "4", "ENTR_YR": "2022", "GRAD_DT": "2026-02-20 00:00:00",
            "FRGN_YN": "N", "TEL_NO": "000-1234-5678", "EMAIL": f"{no}@example.invalid", "UPD_DT": "2026-02-20 10:00:00", **values}


def grade(key, no, **values):
    return {"GRADE_ID": str(key), "STDNT_NO": no, "COURSE_CD": "G001", "YR": "2025", "TERM": "2", "SCORE": "87.5", "GRD": "B+", "UPD_DT": "2026-12-01 10:00:00", **values}


def job(key, no, **values):
    return {"record_id": str(key), "student_no": no, "survey_year": "2026", "outcome_code": "E01", "company_name": "가상산업", "work_sido": "부산", "employed_on": "2026-03-02",
            "updated_at": "2026-06-01T10:00:00+09:00", **values}


def company(no, **values):
    return {"기업번호": no, "기업명": f"가상기업 {no}", "시도": "부산시", "협약시작일": "2024-01-01 00:00:00", "협약종료일": "2027-12-31 00:00:00", **values}


def activity(no, day="2026-05-01 00:00:00", **values):
    return {"기업번호": no, "활동일": day, "활동유형": "기술자문", "내용": "자문", **values}


def intern(key, no, firm, **values):
    return {"실습번호": f"I-{key:05}", "학번": no, "기업번호": firm, "연도": "2025", "시작일": "2025-07-01 00:00:00", "종료일": "2025-08-01 00:00:00", "상태": "수료",
            "표준현장실습": "Y", **values}


def haksa(students, **tables):
    return {"DEPT": [{"DEPT_CD": "010   ", "DEPT_NM": "컴퓨터공학과", "COLLEGE_NM": "공과대학", "ENTR_QUOTA": "150"}],
            "PROFESSOR": [{"PROF_NO": "P10001", "DEPT_CD": "010   ", "EMP_YN": "Y"}], "STUDENT": students,
            "COURSE": [{"COURSE_CD": "G001", "COURSE_NM": "교양", "CREDIT": "3"}], **tables}
