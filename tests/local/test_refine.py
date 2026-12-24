"""정제 작업을 실제 Glue 이미지와 저장소에서 실행한다 (VAL-30, VAL-31, COL-02의 나머지, 수집부터 정제까지의 연결).
생성한 파일을 수집기가 저장하는 모양 그대로 넣는다. 수집 결과가 생성한 파일과 같다는 것은 test_collect.py에서 확인한다."""
import hashlib
import hmac
import json
import os
import shutil
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from decimal import Decimal

import psycopg
import pyarrow.dataset as ds
import pyarrow.fs
import pytest

import spec_check as spec
from campus import raw as unhidden
from conftest import BUCKETS, ENV, S3_PORT, s3_client
from generator import load
from generator.__main__ import generate
from pipeline import lake, metrics, raw, rules, settings
from pipeline.gate import blocked, reconcile
from pipeline.process import GlueEngine, Processor
from pipeline.runner import DEPENDS, Clock, Runner
from pipeline.sources import KST, SOURCES, Oracle, Postgres, midnight_after
from test_collect import Storage, drop_test_schemas, ops_db  # noqa: F401

pytestmark = pytest.mark.local
UNIVS, DAY, SETS = ("GAON", "NURI"), "2026-12-23", ("CLEAN", "S1", "ERR")


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    folder = tmp_path_factory.mktemp("data")
    generate(folder, ("CLEAN", "S1", "ERR"))
    return folder


@pytest.fixture(scope="module")
def place(admin):
    """이 파일의 시험이 쓰는 저장소 경로. 끝나면 지운다"""
    path = f"_test/refine-{os.urandom(4).hex()}/"
    yield path
    for bucket in BUCKETS:
        for page in admin.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=path):
            if found := page.get("Contents"):
                admin.delete_objects(Bucket=bucket, Delete={"Objects": [{"Key": o["Key"]} for o in found]})


@pytest.fixture(scope="module")
def filesystem():
    return pyarrow.fs.S3FileSystem(access_key=ENV["S3_REFINER_ACCESS_KEY"], secret_key=ENV["S3_REFINER_SECRET_KEY"], endpoint_override=f"127.0.0.1:{S3_PORT}",
                                   scheme="http", region="us-east-1")


class World:
    def __init__(self, data, place, filesystem):
        self.data, self.place, self.fs, self.original, self.counts = data, place, filesystem, {}, {}

    def put(self, client, name, univ):
        tables = self.original[name, univ] = spec.read_university(self.data / name / univ, univ)
        ref = {"as_of": DAY, "run_id": name}
        for source, items in SOURCES.items():
            for t in items:
                body = raw.parquet((raw.ROW_NO, *t.columns), [(i, *(r[c] for c in t.columns)) for i, r in enumerate(tables[t.name], 1)])
                client.put_object(Bucket="lake-raw", Key=f"{self.place}{rules.folder(source, univ, ref)}/{t.name}.parquet", Body=body)
        return [{"univ": univ, "source": s, **ref, "raw": ref, "full": True, "key_check": False, "previous": None, "parents": {p: ref for p in DEPENDS[s]}} for s in SOURCES]

    def read(self, bucket, folder, name, univ):
        path = f"{bucket}/{self.place}{rules.folder(folder, univ, {'as_of': DAY, 'run_id': name})}"
        return ds.dataset(path, filesystem=self.fs, format="parquet").to_table().to_pylist()


@pytest.fixture(scope="module")
def world(data, place, filesystem, admin):
    """대학마다 Glue 작업 한 번에 세 세트의 모든 원천을 정제한다"""
    w, client = World(data, place, filesystem), s3_client("COLLECTOR")

    def run(univ):
        requests = [q for name in SETS for q in w.put(client, name, univ)]
        with GlueEngine(place) as engine:
            return univ, requests, engine(requests)

    with ThreadPoolExecutor(2) as pool:
        for univ, requests, results in pool.map(run, UNIVS):
            for q, result in zip(requests, results):
                w.counts.setdefault((q["run_id"], univ), {"graduate_quarantined": 0})["graduate_quarantined"] += result["graduate_quarantined"]
                w.counts[q["run_id"], univ].update(result["tables"])
    return w


def expected(world, name, univ):
    return json.loads((world.data / name / "expected.json").read_text(encoding="utf-8"))["universities"][univ]


@pytest.mark.parametrize("univ", UNIVS)
@pytest.mark.parametrize("name", SETS)
def test_counts(world, name, univ):
    counts, answer = world.counts[name, univ], expected(world, name, univ)
    assert set(answer["tables"]) == set(rules.RULES)
    for table, want in answer["tables"].items():
        c = counts[table]
        reconcile(table, c, want["input"], None)
        assert (c["read"], c["cause"], c["derived"], c["loaded"]) == (want["input"], want["quarantined"], want["derived"], want["valid"]), table
        # 기업번호가 겹친 2행은 5%와 10건에 못 미치고, 오류를 넣은 취업 등록도 0.8%다
        assert blocked(table, c, first=True) == []
    assert counts["graduate_quarantined"] == answer["graduate_quarantined"]


@pytest.mark.parametrize("univ", UNIVS)
def test_val30_clean_set_has_no_quarantine(world, univ):
    for source, tables in SOURCES.items():
        for t in tables:
            assert world.read("lake-quarantine", f"{source}/{t.name}", "CLEAN", univ) == []


@pytest.mark.parametrize("univ", UNIVS)
def test_val31_quarantine_equals_the_injections(world, univ):
    """격리한 행의 집합과 사유가 주입 목록과 완전히 같다"""
    remaining = {t.name: {r["row_no"]: r["reason_code"] for r in world.read("lake-quarantine", f"{s}/{t.name}", "ERR", univ)} for s, ts in SOURCES.items() for t in ts}
    warnings = {r["row_no"] for r in world.read("lake-quarantine", "EMPLOYMENT/warnings", "ERR", univ)}
    rows = world.original["ERR", univ]
    for injection in expected(world, "ERR", univ)["injections"]:
        for q in injection["quarantine"]:
            def numbers(candidate):
                if "row_no" in candidate:
                    return {candidate["row_no"]}
                key = {k: str(v) for k, v in candidate["key"].items()}
                return {n for n, r in enumerate(rows[q["table"]], 1) if all(r[k] == v for k, v in key.items())}
            candidates = set().union(*map(numbers, q["candidates"]))
            found = {n for n in candidates if remaining[q["table"]].get(n) == q["reason"]}
            assert len(found) == q["count"], (injection["id"], q["table"])
            for n in found:
                del remaining[q["table"]][n]
        for w in injection["warnings"]:
            assert w["warning"] == "STUDENT_NOT_GRADUATED"
            warnings -= {c["row_no"] for c in w["candidates"]}
    assert not any(remaining.values()) and not warnings


@pytest.mark.parametrize("univ", UNIVS)
@pytest.mark.parametrize("name", SETS)
def test_graduate_outcomes_equal_the_answer(world, name, univ):
    """졸업연도와 학과마다 판정한 인원이 정답과 같다. 비율과 비공개 처리는 지표 작업에서 확인한다"""
    counts, home = {}, rules.load(univ)["sido"]
    rows = world.read("lake-refined", "graduate_outcome", name, univ)
    for r in rows:
        code, place = r["outcome_code"], r["work_sido_code"]
        names = ["graduates", "excluded" if code.startswith("EXC_") else "employed" if code.startswith("EMP_") else code.lower()]
        if code.startswith("EMP_"):
            names.append("outside" if code == "EMP_OVERSEAS" else "sido_unknown" if place is None else "local" if place == home else "outside")
        for dept in ("*", r["department_key"]):
            counts.setdefault(str(r["graduation_year"]), {}).setdefault(dept, Counter()).update(names)
    answer = expected(world, name, univ)["employment"]
    assert {y: {d: {k: v for k, v in c.items() if v} for d, c in v.items()} for y, v in answer.items()} == {y: {d: dict(c) for d, c in v.items()} for y, v in counts.items()}
    assert len(rows) == len({r["student_key"] for r in rows})


@pytest.fixture(scope="module")
def measured(world):
    """세트와 대학마다 지표. 숨기기 전의 값이고, 집계와 독립 검산이 하나라도 다르면 실패한다. 집계 계정으로 읽는다"""
    con, found = lake.connect(f"127.0.0.1:{S3_PORT}", ENV["S3_AGGREGATOR_ACCESS_KEY"], ENV["S3_AGGREGATOR_SECRET_KEY"]), {}
    for name in SETS:
        for univ in UNIVS:
            metrics.load(con, f"s3://lake-refined/{world.place}", univ, {s: {"as_of": DAY, "run_id": name} for s in SOURCES})
            rows = unhidden(con, univ, date.fromisoformat(DAY), world.counts[name, univ]["graduate_quarantined"])
            found[name, univ] = {(r["metric_code"], r["ref_year"], r["department_key"], r["segment"]): r for r in rows}
    return found


@pytest.mark.parametrize("univ", UNIVS)
@pytest.mark.parametrize("name", SETS)
def test_met03_val30_metrics(world, measured, name, univ):
    """MET-03: 집계와 검산이 같다. VAL-30: 취업 지표의 분자와 분모는 생성기의 정답에서 구한 값과도 같다"""
    found, answer = measured[name, univ], expected(world, name, univ)
    codes = set(rules.load(univ)["codes"]["metric"].values())
    assert len(codes) == 15 and {k[0] for k in found} == codes | {"GRAD_QUARANTINED_COUNT", "UNREGISTERED_COUNT", "QUARANTINED_COUNT", "SIDO_UNKNOWN_COUNT"}
    # 졸업 기간이 끝나지 않은 2027년은 정답에는 있지만 계산하지 않는다
    assert {k[1] for k in found if k[0] == "EMP_RATE"} == {2024, 2025, 2026} == {int(y) for y in answer["employment"]} - {2027}
    for year in (2024, 2025, 2026):
        for dept, c in answer["employment"][str(year)].items():
            target, known = c["graduates"] - c["excluded"], c["graduates"] - c["unknown_unregistered"] - c["unknown_quarantined"]
            want = {"EMP_RATE": (c["employed"], target), "EMP_INFO_RATE": (known, c["graduates"])}
            if dept == "*":
                want |= {"LOCAL_EMP_COUNT": (c["local"], None), "LOCAL_SETTLE_RATE": (c["local"], c["employed"]), "LOCAL_EMP_RATE": (c["local"], target),
                         "OUTSIDE_EMP_RATE": (c["outside"], target), "WEIGHTED_EMP_RATE": (Decimal(7 * c["local"] + 3 * c["outside"]) / 10, target),
                         "UNREGISTERED_COUNT": (c["unknown_unregistered"], None), "QUARANTINED_COUNT": (c["unknown_quarantined"], None), "SIDO_UNKNOWN_COUNT": (c["sido_unknown"], None)}
            assert {code: (found[code, year, dept, "*"]["numerator"], found[code, year, dept, "*"]["denominator"]) for code in want} == want, (year, dept)
    assert found["GRAD_QUARANTINED_COUNT", 0, "*", "*"]["value"] == answer["graduate_quarantined"]


@pytest.mark.parametrize("univ", UNIVS)
@pytest.mark.parametrize("name", SETS)
def test_sup_hidden_people_are_really_few_or_needed(world, measured, name, univ):
    """SUP-01: 전체 데이터에서도 숨길 목록이 검산과 같다. 졸업자, 확보 인원, 취업대상자, 취업자에 1~4명이 있는 학과는 빠짐없이 숨긴다"""
    con = lake.connect(f"127.0.0.1:{S3_PORT}", ENV["S3_AGGREGATOR_ACCESS_KEY"], ENV["S3_AGGREGATOR_SECRET_KEY"])
    metrics.load(con, f"s3://lake-refined/{world.place}", univ, {s: {"as_of": DAY, "run_id": name} for s in SOURCES})
    rows = metrics.public(con, univ, date.fromisoformat(DAY), world.counts[name, univ]["graduate_quarantined"])
    shown = {(r["metric_code"], r["ref_year"], r["department_key"], r["segment"]): r for r in rows}
    assert shown.keys() == measured[name, univ].keys() and all(r == measured[name, univ][k] for k, r in shown.items() if r["status"] != "SUPPRESSED")
    for year in (2024, 2025, 2026):
        for dept, c in expected(world, name, univ)["employment"][str(year)].items():
            people = (c["graduates"], c["graduates"] - c["unknown_unregistered"] - c["unknown_quarantined"], c["graduates"] - c["excluded"], c["employed"])
            if any(0 < n < 5 for n in people):
                assert shown["EMP_RATE", year, dept, "*"]["status"] == shown["EMP_INFO_RATE", year, dept, "*"]["status"] == "SUPPRESSED", (year, dept)


@pytest.mark.parametrize("univ", UNIVS)
def test_s1_does_not_change_the_metrics(measured, univ):
    """시나리오 1: 중복 3건과 없는 학번 2건은 격리되고 지표는 그대로이다"""
    assert measured["S1", univ] == measured["CLEAN", univ] != measured["ERR", univ]


@pytest.mark.parametrize("univ", UNIVS)
def test_every_refined_value(world, univ):
    """정제한 모든 값이, 설계서의 코드 표로 따로 바꾼 값과 같다"""
    second, activity = univ == "NURI", spec.activity_codes()
    codes = {"status": spec.codes(univ, "학적 상태"), "outcome": spec.codes(univ, "졸업 후 상태"), "sido": spec.SIDO_CODE,
             "activity": {c[second]: n for n, c in activity.items()}, "internship": {c[2 + second]: n for n, c in activity.items()}}

    def key(number):
        return str(uuid.UUID(bytes=hmac.new(ENV["STUDENT_KEY_SECRET"].encode(), f"{univ}|{number}".encode(), hashlib.sha256).digest()[:16]))

    def convert(c, v):
        if v is None:
            return None
        if c.kind in ("student", "professor"):
            return key(v)
        if c.kind == "int":
            return int(v)
        if c.kind.startswith("decimal"):
            return Decimal(v)
        if c.kind == "date":
            return date.fromisoformat(v[:10])
        if c.kind == "timestamp":
            moment = datetime.fromisoformat(v)
            return moment if moment.tzinfo else moment.replace(tzinfo=KST)
        name = c.kind.removeprefix("code:")
        return v == "Y" if name == "yn" else codes[name][v] if c.kind.startswith("code:") and name in codes else v

    for table, rule in rules.RULES.items():
        columns = [c for c in rule.columns if not c.pii]
        found = [{k: v for k, v in r.items() if k != "is_passed"} for r in world.read("lake-refined", rule.table, "CLEAN", univ)]
        want = [{c.name: convert(c, r[c.source]) for c in columns} for r in world.original["CLEAN", univ][table]]
        assert set(found[0]) == {c.name for c in columns}, table
        order = [c.name for c in rule.columns if c.source in rule.keys]
        def by_key(r): return tuple(r[n] for n in order)
        assert sorted(found, key=by_key) == sorted(want, key=by_key), table
    passed = Counter((r["letter_grade"] == "F", r["is_passed"]) for r in world.read("lake-refined", "grade", "CLEAN", univ))
    assert set(passed) == {(True, False), (False, True)}
    people = {(r["student_key"], r["student_no"], r["full_name"], r["phone"], r["email"]) for r in world.read("lake-pii", "student", "CLEAN", univ)}
    assert people == {(key(r["STDNT_NO"]), r["STDNT_NO"], r["STDNT_NM"], r["TEL_NO"], r["EMAIL"]) for r in world.original["CLEAN", univ]["STUDENT"]}


def test_collect_and_refine(data, ops_db, admin, place, filesystem, tmp_path):  # noqa: F811
    """실제 Oracle에서 수집한 원본을 이어서 정제하고 실행 기록을 남긴다. 7일치와 재처리는 test_days.py에서 확인한다"""
    prefix, univ = place + "flow/", settings.universities()["GAON"]
    load.load(data / "CLEAN", "GAON", ENV, inbox=tmp_path, name="TEST_GAON")
    shutil.move(tmp_path / "TEST_GAON", tmp_path / "GAON")
    engine = GlueEngine(prefix)
    processor = Processor(univ, ops_db, engine, filesystem, prefix)
    with psycopg.connect(**ops_db.login) as con:
        con.execute("delete from pipeline_run where university_id = %s", (univ.id,))
    day = date.fromisoformat(DAY)
    runner = Runner(univ, ops_db, Storage(prefix), Oracle(**load.haksa_login(ENV, "TEST_GAON"), schema="TEST_GAON_HAKSA"),
                    Postgres(load.lms_login(ENV, "TEST_GAON"), "test_gaon"), tmp_path, processor, processor.known, Clock(now=lambda: midnight_after(day)))
    answer = expected(type("W", (), {"data": data}), "CLEAN", "GAON")["tables"]
    with engine:
        for source in ("HAKSA", "HAKSA_GRADE", "EMPLOYMENT"):
            assert runner.run_source(source, day) == "ACCEPTED", ops_db.last(univ.id, source, day)
            saved = ops_db.counts(ops_db.last(univ.id, source, day)["run_id"])
            assert {t: c["valid"] for t, c in saved.items()} == {t.name: answer[t.name]["valid"] for t in SOURCES[source]}
    # 다음 날의 전체 키 대조에 쓸 어제 상태
    known = processor.known("HAKSA_GRADE", day)["GRADE"]
    assert known == {r["GRADE_ID"]: r["UPD_DT"] for r in spec.read_csv(data / "CLEAN/GAON/haksa/GRADE.csv")}
