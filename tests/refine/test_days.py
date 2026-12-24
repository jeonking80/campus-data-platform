"""수집기와 정제를 이어서 하루씩 실행한다 (STA-07, 08, 11, 13, 15와 RUN-02, 04, 07의 규칙).
학사 DB는 SQLite, 저장소는 임시 폴더로 대신한다. 실행 기록에는 실제 PostgreSQL을 쓴다. 7일치 전체 데이터는 로컬 시험에서 확인한다."""
import io
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime

import pyarrow.dataset as ds
import pytest
from pyarrow.fs import LocalFileSystem, SubTreeFileSystem

from harness import FakeClock, lms, pg  # noqa: F401
from lab import SECRET, grade, haksa, student
from pipeline import ops, refine, rules, settings
from pipeline.process import Processor
from pipeline.runner import Runner
from pipeline.sources import SOURCES, SourceUnavailable, midnight_after, text

NO, OTHER = "2022010001", "2022010002"
THU, FRI, SAT, SUN, MON, TUE, WED = (date(2026, 12, d) for d in range(17, 24))      # 20일이 일요일
SOURCE_NAMES = ("HAKSA", "HAKSA_GRADE")


class SmallHaksa:
    schema, placeholder = "HAKSA", "?"

    def __init__(self):
        self.con, self.down = sqlite3.connect(":memory:", isolation_level=None), False
        self.con.execute("attach ':memory:' as HAKSA")
        for source in SOURCE_NAMES:
            for t in SOURCES[source]:
                self.con.execute(f"create table HAKSA.{t.source_name} ({', '.join(c + ' integer' * (c == 'GRADE_ID') for c in t.columns)}, primary key ({', '.join(t.keys)}))")

    @contextmanager
    def snapshot(self):
        if self.down:
            raise SourceUnavailable("학사 DB에 접속할 수 없음")
        yield lambda sql, params=(): [tuple(map(text, r)) for r in self.con.execute(sql, list(params))]

    def moment(self, value):
        return f"{value:%Y-%m-%d %H:%M:%S}"

    def put(self, table, *rows):
        for r in rows:
            self.con.execute(f"insert or replace into HAKSA.{table} ({', '.join(r)}) values ({', '.join('?' * len(r))})", list(r.values()))

    def delete(self, *numbers):
        for n in numbers:
            self.con.execute("delete from HAKSA.GRADE where GRADE_ID = ?", [str(n)])


class FolderStorage:
    def __init__(self, root):
        self.root = root

    def put_object(self, Bucket, Key, Body, IfNoneMatch):
        path = self.root / Bucket / Key
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "xb") as f:
            f.write(Body)

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO((self.root / Bucket / Key).read_bytes())}


class School:
    """대학 하나의 원천, 저장소, 실행기"""
    def __init__(self, spark, pg, root, univ):  # noqa: F811
        self.root, self.haksa, self.clock, self.ops, self.requests = root, SmallHaksa(), FakeClock(THU), ops.Ops(pg["ops"]), []
        for table, rows in haksa([student(NO), student(OTHER)]).items():
            self.haksa.put(table, *rows)
        # 처음부터 있던 성적. 앞의 넷은 시험마다 바뀌고 나머지는 그대로다
        self.haksa.put("GRADE", *(grade(i, NO) for i in range(1, 21)))

        def engine(requests):
            self.requests += requests
            return [refine.refine(spark, lambda bucket, path: f"file://{root}/{bucket}/{path}", SECRET, q) for q in requests]
        univ = settings.universities()[univ]
        processor = Processor(univ, self.ops, engine, SubTreeFileSystem(str(root), LocalFileSystem()))
        self.runner = Runner(univ, self.ops, FolderStorage(root), self.haksa, None, root, processor, processor.known, self.clock)

    def day(self, day):
        self.clock.time = max(self.clock.time, midnight_after(day).replace(hour=5))
        return [self.runner.run_source(s, day) for s in SOURCE_NAMES]

    def good(self, day):
        assert self.day(day) == ["ACCEPTED"] * 2

    def last(self, day, source="HAKSA_GRADE"):
        return self.ops.last(self.runner.univ.id, source, day)

    def read(self, bucket, name, day, source="HAKSA_GRADE"):
        run = self.last(day, source)
        folder = rules.folder(name, self.runner.univ.code, {"as_of": day.isoformat(), "run_id": run["run_id"]})
        return ds.dataset(str(self.root / bucket / folder), format="parquet").to_table().to_pylist()

    def scores(self, day):
        return {r["grade_id"]: float(r["raw_score"]) for r in self.read("lake-refined", "grade", day)}

    def read_keys(self, day):
        """그날 원천에서 읽은 성적 번호"""
        run = self.last(day)
        path = self.root / "lake-raw" / rules.folder("HAKSA_GRADE", self.runner.univ.code, {"as_of": day.isoformat(), "run_id": run["run_id"]}) / "GRADE.parquet"
        return [int(r["GRADE_ID"]) for r in ds.dataset(str(path)).to_table().to_pylist()]

    def counts(self, day):
        return self.ops.counts(self.last(day)["run_id"])["GRADE"]

    def result(self, *days):
        """실행 번호를 뺀 모든 결과. 재처리한 결과를 비교할 때 쓴다"""
        found = {}
        for day in days:
            for source in SOURCE_NAMES:
                counts = self.ops.counts(self.last(day, source)["run_id"])
                found[day, source, "counts"] = {t: {k: v for k, v in c.items() if k != "run_id"} for t, c in counts.items()}
                for t in SOURCES[source]:
                    for bucket, name in (("lake-refined", rules.RULES[t.name].table), ("lake-quarantine", f"{source}/{t.name}")):
                        rows = [{k: v for k, v in r.items() if k != "run_id"} for r in self.read(bucket, name, day, source)]
                        found[day, name] = sorted(map(str, rows))
        return found


@pytest.fixture
def school(spark, pg, lms, tmp_path):  # noqa: F811
    return School(spark, pg, tmp_path / "GAON", "GAON")


def at(day, hour=10):
    return f"{datetime(day.year, day.month, day.day, hour):%Y-%m-%d %H:%M:%S}"


def week(school, days):
    """2일 늦은 성적 101, 5일 늦은 성적 102, 5일 늦은 정정 3, 일요일에 입력된 103과 고친 4, 일요일 자정이 지나 입력된 104, 그사이 지워진 5.
    days에 있는 날만 실행하고, 원천은 그대로 바뀐다"""
    def thu(h): h.put("GRADE", grade(6, NO, UPD_DT=at(THU)))                    # 바뀐 것 없이 수정 시각만 있는 행. 겹쳐 읽는다
    def sat(h): h.put("GRADE", grade(101, NO, UPD_DT=at(THU, 9)))               # 17일에 고친 것이 19일에야 보임
    def sun(h):
        h.put("GRADE", grade(102, OTHER, UPD_DT=at(date(2026, 12, 15))), grade(3, NO, SCORE="99", UPD_DT=at(date(2026, 12, 15), 11)))
        h.put("GRADE", grade(103, NO, UPD_DT=at(SUN)), grade(4, NO, SCORE="98", UPD_DT=at(SUN)), grade(104, NO, UPD_DT=at(MON, 2)))
        h.delete(5)
    changes = {THU: thu, SAT: sat, SUN: sun}
    for day in (THU, FRI, SAT, SUN, MON, TUE):
        if day in changes:
            changes[day](school.haksa)
        if day in days:
            yield day


def test_week(school):
    """STA-07, STA-08, STA-13. 이어서 원천을 바꾼 뒤 일요일부터 재처리한다 (RUN-02, RUN-07)"""
    days = (THU, FRI, SAT, SUN, MON)
    for day in week(school, days):
        school.good(day)
    before = {d: school.scores(d) for d in days}
    assert 101 not in before[FRI] and 101 in before[SAT]                                    # STA-07: 겹쳐 읽은 구간에서 반영
    assert school.last(SAT)["key_check"] is False and school.last(SUN)["key_check"] is True
    assert 102 not in before[SAT] and before[SAT][3] == 87.5 and 102 in before[SUN] and before[SUN][3] == 99      # STA-08
    assert sorted(school.read_keys(SUN)) == [3, 4, 6, 101, 102, 103]                         # STA-13: 한 번씩만 읽음
    assert before[SUN][4] == 98 and 103 in before[SUN] and school.counts(SUN)["cause"] == 0
    assert 5 in before[SAT] and 5 not in before[SUN] and 104 not in before[SUN] and 104 in before[MON]

    # 재처리는 원천을 다시 읽지 않는다. 행을 지우고 값을 바꾸고 접속까지 끊어도 결과가 같다
    result, requests = school.result(SUN, MON), len(school.requests)
    runs = [school.last(d)["run_id"] for d in (SUN, MON)]
    school.haksa.put("GRADE", grade(1, NO, SCORE="10", UPD_DT=at(SUN)))
    school.haksa.delete(2, 103)
    school.haksa.down = True
    done = school.runner.reprocess(SUN)
    assert [done[d][s] for d in (SUN, MON) for s in SOURCE_NAMES] == ["ACCEPTED"] * 4 and len(school.requests) == requests + 4
    assert school.result(SUN, MON) == result and [school.last(d)["raw_run_id"] for d in (SUN, MON)] == runs
    assert [school.last(d)["key_check"] for d in (SUN, MON)] == [True, False]


def test_sta11_missed_days(school):
    """금요일과 토요일을 실행하지 않고 일요일에 실행한다. 일요일의 전체 키 대조가 가리지 않도록 월, 화를 쉰 경우도 본다"""
    school.good(THU)
    school.haksa.put("GRADE", grade(201, NO, UPD_DT=at(FRI)), grade(1, NO, SCORE="91", UPD_DT=at(SAT)))
    school.good(SUN)
    school.haksa.put("GRADE", grade(202, NO, UPD_DT=at(MON)), grade(2, NO, SCORE="92", UPD_DT=at(TUE)))
    school.good(WED)
    assert all(school.last(d) is None for d in (FRI, SAT, MON, TUE))        # 빠진 날은 기록이 없다. '미수집'으로 보인다
    assert school.last(WED)["key_check"] is False
    found = school.scores(WED)
    assert {201, 202} <= found.keys() and (found[1], found[2]) == (91, 92) and len(found) == 22


def test_sta15_failed_sunday(school):
    """일요일에 실패하면 월요일에 전체 키 대조를 한다"""
    school.good(SAT)
    school.haksa.delete(5)
    school.haksa.put("GRADE", grade(102, NO, UPD_DT=at(date(2026, 12, 10))))
    school.haksa.down = True
    assert school.day(SUN)[0] == "FAILED"
    school.haksa.down = False
    school.good(MON)
    assert school.last(MON)["key_check"] is True and 5 not in school.scores(MON) and 102 in school.scores(MON)
    school.good(TUE)
    assert school.last(TUE)["key_check"] is False


def test_run04_fixed_mapping(spark, pg, lms, tmp_path, monkeypatch):  # noqa: F811
    """매핑을 고치고 첫날부터 재처리하면, 처음부터 고친 매핑으로 돌린 것과 같다"""
    right, days = rules.load("GAON"), (THU, FRI)
    wrong = {**right, "codes": {**right["codes"], "status": {k: v for k, v in right["codes"]["status"].items() if k != "40"}}}

    def run(name, mapping):
        school = School(spark, pg, tmp_path / name, "GAON")
        monkeypatch.setattr(refine, "load", lambda univ: mapping)
        for day in week(school, days):
            school.good(day)
        return school
    want = run("right", right).result(*days)
    lms.execute("truncate pipeline_run cascade")
    school = run("wrong", wrong)
    assert school.scores(FRI) == {} and school.result(*days) != want        # 졸업 학생이 모두 격리됐다
    monkeypatch.setattr(refine, "load", lambda univ: right)
    assert list(school.runner.reprocess(THU)) == list(days)
    assert school.result(*days) == want


def test_run14_first_day_accepted_later(school, monkeypatch):
    """첫날이 중단돼 둘째 날이 원천 전체를 읽었다면, 첫날을 고쳐 재처리해도 그사이 지워진 성적이 되살아나지 않는다"""
    right = rules.load("GAON")
    monkeypatch.setattr(refine, "load", lambda univ: {**right, "codes": {**right["codes"], "letter": {"Z": "Z"}}})
    school.haksa.put("GRADE", *(grade(i, NO) for i in range(21, 61)))       # 중단 기준은 50건부터다
    assert school.day(THU) == ["ACCEPTED", "BLOCKED"]
    school.haksa.delete(5)
    monkeypatch.setattr(refine, "load", lambda univ: right)
    school.good(FRI)
    before = school.scores(FRI)
    assert school.last(FRI)["range_from"] is None and 5 not in before and len(before) == 59
    school.haksa.down = True
    done = school.runner.reprocess(THU)
    assert [done[d][s] for d in (THU, FRI) for s in SOURCE_NAMES] == ["ACCEPTED"] * 4
    assert 5 in school.scores(THU) and school.scores(FRI) == before and school.counts(FRI)["deleted_valid"] == 1
