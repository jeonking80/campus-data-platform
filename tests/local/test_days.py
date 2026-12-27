"""7일치 데이터를 실제 Oracle, LMS, 저장소, Glue로 하루씩 수집하고 정제한다 (STA-01~14의 전체 흐름, RUN-01, 02, 06, 07).
날마다 정제한 건수와 변경 사례의 상태가 생성기의 정답과 같은지 보고, 원천을 바꾼 뒤 재처리해 결과가 그대로인지 본다."""
import hashlib
import hmac
import json
import shutil
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from itertools import count

import psycopg
import pyarrow.dataset as ds
import pytest

import spec_check as spec
from conftest import ENV, S3_PORT, s3_client
from generator import load
from generator.timeline import DAYS, collected_at
from pipeline import lake, metrics, rules, settings
from pipeline.process import GlueEngine, Processor
from pipeline.runner import DEPENDS, Clock, Runner
from pipeline.sources import KST, SOURCES, Oracle, Postgres
from test_collect import Storage, data, drop_test_schemas, ops_db  # noqa: F401
from test_refine import filesystem, place  # noqa: F401

pytestmark = pytest.mark.local
UNIVS, SUNDAY, LAST = ("GAON", "NURI"), date(2026, 12, 20), DAYS[-1]
GOOD = {s: "ACCEPTED" for s in DEPENDS}


class School:
    def __init__(self, univ, data, ops_db, place, filesystem, inbox):  # noqa: F811
        self.univ, self.data, self.ops, self.inbox, self.fs, self.today = settings.universities()[univ], data / "DAYS", ops_db, inbox, filesystem, DAYS[0]
        self.name, self.prefix, self.engine = f"TEST_{univ}", f"{place}days/", GlueEngine(f"{place}days/")
        self.answer = json.loads((self.data / "expected.json").read_text(encoding="utf-8"))["universities"][univ]
        with psycopg.connect(**ops_db.login) as con:
            con.execute("delete from pipeline_run where university_id = %s", (self.univ.id,))
        self.con = lake.connect(f"127.0.0.1:{S3_PORT}", ENV["S3_AGGREGATOR_ACCESS_KEY"], ENV["S3_AGGREGATOR_SECRET_KEY"])
        self.processor = Processor(self.univ, ops_db, self.engine, filesystem, self.prefix)
        ticks = count()          # 시계가 멈춰 있으면 같은 날의 두 실행이 시작 시각까지 같아 순서를 알 수 없다
        haksa = Oracle(**load.haksa_login(ENV, self.name), schema=f"{self.name}_HAKSA")
        self.runner = Runner(self.univ, ops_db, Storage(self.prefix), haksa, Postgres(load.lms_login(ENV, self.name), self.name.lower()), inbox,
                             self.processor, self.processor.known, Clock(now=lambda: (collected_at(self.today) + timedelta(milliseconds=next(ticks))).replace(tzinfo=KST)))

    def start(self):
        load.load(self.data, self.univ.code, ENV, DAYS[0], self.inbox, self.name)
        shutil.move(self.inbox / self.name, self.inbox / self.univ.code)

    def go_on(self, previous, day):
        """다음 날 05시의 원천으로 바꾼다"""
        self.today, folder = day, self.data / self.univ.code
        with load.oracle_admin(ENV) as oracle, load.lms_admin(ENV) as lms:
            load.apply_events(oracle, lms, self.name, load.events_between(folder, collected_at(previous), collected_at(day)))
        for file in (folder / "employment" / day.isoformat()).iterdir():
            shutil.copyfile(file, self.inbox / self.univ.code / "employment" / file.name)

    def table(self, bucket, name, day, source):
        run = self.ops.last(self.univ.id, source, day)
        path = f"{bucket}/{self.prefix}{rules.folder(name, self.univ.code, {'as_of': day.isoformat(), 'run_id': run['run_id']})}"
        return ds.dataset(path, filesystem=self.fs, format="parquet").to_table()

    def check(self, day):
        """건수와 변경 사례가 정답과 같다"""
        found = {}
        for source in DEPENDS:
            for t, c in self.ops.counts(self.ops.last(self.univ.id, source, day)["run_id"]).items():
                found[t] = {"valid": c["valid"], "quarantined": c["quarantined"]}
        assert found == self.answer["daily"][day.isoformat()], day
        cases = {}
        for case in self.answer["changes"]:
            cases.setdefault(case["table"], []).append(case)
        for name, wanted in cases.items():
            rule, source = rules.RULES[name], rules.SOURCE_OF[name]
            keys = [next(c for c in rule.columns if c.source == k) for k in rule.keys]
            valid = {tuple(str(r[c.name]) for c in keys): r for r in self.table("lake-refined", rule.table, day, source).to_pylist()}
            bad = {tuple(json.loads(r["raw"])[k] for k in rule.keys) for r in self.table("lake-quarantine", f"{source}/{name}", day, source).to_pylist()}
            for case in wanted:
                original = tuple(str(case["key"][k]) for k in rule.keys)
                key = tuple(self.pseudonym(v) if c.kind in ("student", "professor") else v for c, v in zip(keys, original))
                assert ("유효" if key in valid else "격리" if original in bad else "없음") == case["days"][day.isoformat()], (name, original, day)
                if "column" in case and key in valid:
                    column, want = next(c.name for c in rule.columns if c.source == case["column"]), case["values"][day.isoformat()]
                    if column in ("status_code", "outcome_code"):
                        want = spec.codes(self.univ.code, "학적 상태" if column == "status_code" else "졸업 후 상태")[want]
                    found = valid[key][column]
                    assert (float(found) if isinstance(want, (int, float)) else found) == want, (name, original, day)

    def pseudonym(self, number):
        digest = hmac.new(ENV["STUDENT_KEY_SECRET"].encode(), f"{self.univ.code}|{number}".encode(), hashlib.sha256).digest()
        return str(uuid.UUID(bytes=digest[:16]))

    def hashes(self, *days):
        """날짜와 표마다 정제, 상태, 격리 결과의 해시. 실행 번호는 뺀다"""
        def one(item):
            day, bucket, name, source = item
            table = self.table(bucket, name, day, source)
            rows = sorted(map(repr, table.select([c for c in table.column_names if c != "run_id"]).to_pylist()))
            return item[:3], (len(rows), hashlib.sha256("\n".join(rows).encode()).hexdigest())
        items = [(d, b, n, s) for d in days for s, ts in SOURCES.items() for t in ts
                 for b, n in (("lake-refined", rules.RULES[t.name].table), ("lake-quarantine", f"{s}/{t.name}"))]
        items += [(d, "lake-pii", f"state/{t.name}", s) for d in days for s in ("HAKSA_GRADE", "LMS_ENROLL") for t in SOURCES[s]]
        items += [(d, "lake-refined", "graduate_outcome", "EMPLOYMENT") for d in days] + [(d, "lake-pii", "student", "HAKSA") for d in days]
        return dict(map(one, items))

    def metrics(self, day):
        """그날의 지표. 집계나 숨길 목록이 검산과 다르면 실패한다"""
        runs = {s: {"as_of": day.isoformat(), "run_id": r} for s, r in self.runs(day).items()}
        metrics.load(self.con, f"s3://lake-refined/{self.prefix}", self.univ.code, runs)
        rows = metrics.public(self.con, self.univ.code, day, self.ops.get(runs["HAKSA"]["run_id"])["graduate_quarantined"])
        return sorted(rows, key=lambda r: [r[c] for c in ("formula_version", "metric_code", "ref_year", "department_key", "segment")])

    def runs(self, day):
        return {s: self.ops.last(self.univ.id, s, day)["run_id"] for s in DEPENDS}


def follow(school):
    """한 대학의 7일과 재처리"""
    try:
        school.start()
        measured = {}
        for previous, day in zip((None, *DAYS), DAYS):
            if previous:
                school.go_on(previous, day)
            assert school.runner.run_day(day) == GOOD, day
            school.check(day)
            measured[day] = school.metrics(day)
        assert measured[DAYS[0]] != measured[LAST]
        days = [d for d in DAYS if d >= SUNDAY]
        want, before = school.hashes(*days), {d: school.runs(d) for d in days}

        # RUN-02, RUN-07: 원천을 모두 지우고 접속할 수 없게 한 뒤 일요일부터 재처리한다
        with load.oracle_admin(ENV) as oracle, load.lms_admin(ENV) as lms:
            for t in ("GRADE", "ADVISOR", "STUDENT"):
                oracle.cursor().execute(f"delete from {school.name}_HAKSA.{t}")
            oracle.commit()
            lms.execute(f"delete from {school.name}.enrollment")
        shutil.rmtree(school.inbox / school.univ.code)
        assert school.runner.reprocess(SUNDAY) == {d: GOOD for d in days}
        assert all(school.runs(d)[s] != before[d][s] for d in days for s in DEPENDS)
        assert school.hashes(*days) == want and {d: school.metrics(d) for d in days} == {d: measured[d] for d in days}

        # RUN-01: 마지막 날을 두 번 더 한다. RUN-06: 그 가운데 한 번은 성적을 쓰는 도중에 강제로 끝낸다
        kept, stop = school.runs(LAST), threading.Event()
        killer = threading.Thread(target=kill_while_writing, args=(school, stop))
        killer.start()
        results = school.runner.reprocess(LAST)[LAST]
        stop.set()
        killer.join()
        assert results["HAKSA"] == "ACCEPTED" and results["HAKSA_GRADE"] == "FAILED"
        broken = school.ops.last(school.univ.id, "HAKSA_GRADE", LAST)
        assert broken["failure"] == "ERROR" and school.ops.counts(broken["run_id"]) == {}
        assert school.partial and school.ops.accepted(school.univ.id, "HAKSA_GRADE")["run_id"] == kept["HAKSA_GRADE"]
        assert school.runner.unfinished() == LAST       # 뒤에 이어받은 날짜가 없어도 끝나지 않은 것이다
        last = {k: v for k, v in want.items() if k[0] == LAST}
        for _ in range(2):
            assert school.runner.reprocess(LAST) == {LAST: GOOD}
            assert school.hashes(LAST) == last and school.metrics(LAST) == measured[LAST]
        assert school.runner.unfinished() is None
    finally:
        school.engine.close()


def kill_while_writing(school, stop):
    """새 실행의 결과 파일이 저장소에 나타나자마자 Glue 컨테이너를 끝낸다"""
    client, school.partial = s3_client("REFINER"), []
    prefix = f"{school.prefix}state/GRADE/univ={school.univ.code}/as_of={LAST.isoformat()}/"
    known = {o["Key"] for o in client.list_objects_v2(Bucket="lake-pii", Prefix=prefix).get("Contents", [])}
    while not stop.is_set():
        found = {o["Key"] for o in client.list_objects_v2(Bucket="lake-pii", Prefix=prefix).get("Contents", [])} - known
        if found:
            school.partial = sorted(found)
            school.engine.kill()
            return
        time.sleep(0.02)


def test_seven_days_and_reprocess(data, ops_db, admin, place, filesystem, tmp_path):  # noqa: F811
    schools = [School(u, data, ops_db, place, filesystem, tmp_path / u) for u in UNIVS]
    with ThreadPoolExecutor(2) as pool:
        for done in [pool.submit(follow, s) for s in schools]:
            done.result()
