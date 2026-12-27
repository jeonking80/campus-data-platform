"""GEN-01~05와 기대값의 검산. 실행: uv run pytest tests/unit"""
import hashlib
import json
import os
import re
import subprocess
import sys
from collections import Counter
from datetime import date
from pathlib import Path

import pytest

import spec_check as spec
from generator.career import one_per_year
from generator import reference, write

ROOT = Path(__file__).resolve().parents[2]
UNIVS = ("GAON", "NURI")
# 모든 파일의 해시를 합친 값. 생성기를 일부러 바꿨을 때만 새 값으로 고친다
ALL_FILES = "b0dc6ab221ea3b67ebb7422df96610c728fa3257e570465248b8d799e1052386"


@pytest.fixture(scope="session")
def outputs(tmp_path_factory):
    """따로 띄운 프로세스 2개에서 만든다. 집합의 순서가 달라도 결과가 같은지 보려고 해시 시드를 다르게 준다"""
    folders = [tmp_path_factory.mktemp(f"run{i}") for i in range(2)]
    runs = [subprocess.Popen([sys.executable, "-m", "generator", "--out", str(f)], cwd=ROOT, env={**os.environ, "PYTHONHASHSEED": str(i + 1)})
            for i, f in enumerate(folders)]
    assert [r.wait(timeout=120) for r in runs] == [0, 0]
    return folders


@pytest.fixture(scope="session")
def data(outputs):
    root = outputs[0]
    return {name: ({u: spec.read_university(root / name / u, u) for u in UNIVS}, json.loads((root / name / "expected.json").read_text(encoding="utf-8")))
            for name in ("CLEAN", "S1", "ERR")}


@pytest.fixture(scope="session")
def checked(data):
    return {(name, u): spec.quarantine(u, tables[u]) for name, (tables, _) in data.items() for u in UNIVS}


def digests(folder):
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.rglob("*")) if p.is_file()}


def test_gen01_same_seed_same_files(outputs):
    first, second = map(digests, outputs)
    # 세트 3개 × 대학 2곳 × (DB 10, 취업 2, 엑셀 1) + 변경 이력 2곳 × (DB 10, 이력 1, 엑셀 1, 취업 7일 × 2) + 기대값 4
    assert len(first) == 3 * 2 * 13 + 2 * 26 + 4 and first == second
    # 다른 PC와 다른 파이썬 버전에서도 같아야 한다
    assert hashlib.sha256("\n".join(f"{k} {v}" for k, v in sorted(first.items())).encode()).hexdigest() == ALL_FILES


def test_gen01_other_seed_changes_data(tmp_path, outputs):
    subprocess.run([sys.executable, "-m", "generator", "--out", str(tmp_path), "--set", "CLEAN", "--seed", "1"], cwd=ROOT, check=True)
    name = "CLEAN/GAON/haksa/STUDENT.csv"
    assert digests(tmp_path)[name] != digests(outputs[0])[name]


def test_gen02_size(data):
    tables = data["CLEAN"][0]
    total = Counter()
    for t in tables.values():
        total.update({name: len(rows) for name, rows in t.items()})
    for name, planned in {"STUDENT": 8600, "GRADE": 100_000, "LMS_ENROLLMENT": 50_000, "PROGRAM_PARTICIPATION": 10_000, "COMPANY": 150,
                          "EMPLOYMENT": 3600}.items():
        assert abs(total[name] / planned - 1) <= 0.05, (name, total[name])
    interns = Counter(r["연도"] for t in tables.values() for r in t["INTERNSHIP"])
    assert set(interns) == {"2023", "2024", "2025", "2026"} and all(abs(n / 600 - 1) <= 0.05 for n in interns.values())
    for u, enrolled, registered in (("GAON", 3000, 720), ("NURI", 2000, 480)):
        status = spec.codes(u, "학적 상태")
        assert sum(status[s["STATUS_CD"]] == "ENROLLED" for s in tables[u]["STUDENT"]) == enrolled
        assert Counter(r["survey_year"] for r in tables[u]["EMPLOYMENT"]) == {y: registered for y in ("2024", "2025", "2026")}
        active = {s["STDNT_NO"] for s in tables[u]["STUDENT"] if status[s["STATUS_CD"]] == "ENROLLED"}
        assert active <= {a["STDNT_NO"] for a in tables[u]["ADVISOR"] if a["END_DT"] is None}


@pytest.mark.parametrize("univ", UNIVS)
def test_gen03_required_cases(data, univ):
    t, expected = data["CLEAN"][0][univ], data["CLEAN"][1]
    status, outcome = spec.codes(univ, "학적 상태"), spec.codes(univ, "졸업 후 상태")
    people = {s["STDNT_NO"]: s for s in t["STUDENT"]}
    kinds = Counter(status[s["STATUS_CD"]] for s in people.values())
    assert all(kinds[k] for k in ("ENROLLED", "ON_LEAVE", "COMPLETED", "GRADUATED", "WITHDRAWN"))
    assert any(status[s["STATUS_CD"]] == "ON_LEAVE" and s["GRADE_YR"] == "4" for s in people.values())
    graduates = Counter(s["DEPT_CD"] for s in people.values() if s["GRAD_DT"] and "2025-03" <= s["GRAD_DT"] < "2026-03")
    assert 0 < min(graduates.values()) < 5
    foreign = {no for no, s in people.items() if s["FRGN_YN"] == "Y" and s["GRAD_DT"]}
    assert foreign and foreign - {r["student_no"] for r in t["EMPLOYMENT"]}
    jobs = [r for r in t["EMPLOYMENT"] if outcome[r["outcome_code"]].startswith("EMP_") and r["student_no"] not in foreign]
    assert any(r["work_sido"] is None and outcome[r["outcome_code"]] != "EMP_OVERSEAS" for r in jobs)
    assert any(outcome[r["outcome_code"]] == "EMP_OVERSEAS" and spec.SIDO_CODE.get(r["work_sido"]) == spec.LOCAL[univ] for r in jobs)
    days = {(r["survey_year"], r["employed_on"]) for r in jobs}
    assert any(r["employed_on"] is None for r in jobs)
    assert {("2025", "2025-12-31"), ("2025", "2026-01-01"), ("2026", "2026-12-28")} <= days
    assert any(e["enrolled_on"] > "2026-12-23" for e in t["LMS_ENROLLMENT"]) and any(i["시작일"] > "2026-12-23" for i in t["INTERNSHIP"])
    if univ == "GAON":      # 가온대 학번에는 입학한 학과의 번호가 들어 있어 전과를 데이터로 확인할 수 있다
        assert any(int(no[4:6]) * 10 != int(s["DEPT_CD"]) for no, s in people.items())
    assert expected["universities"][univ]["cases"]["전과"]


def test_gen03_changes(outputs):
    changes = json.loads((outputs[0] / "DAYS" / "expected.json").read_text(encoding="utf-8"))["universities"]
    for u in UNIVS:
        assert {"휴학", "복학", "전과"} <= {c["description"] for c in changes[u]["changes"]}


@pytest.mark.parametrize("name", ("CLEAN", "S1", "ERR", "DAYS"))
def test_gen04_no_real_personal_data(outputs, data, name):
    if name == "DAYS":
        sets = []
        for u in UNIVS:
            folder = outputs[0] / name / u
            t = spec.read_university(folder, u, databases=("initial/haksa", "initial/lms"))
            t["STUDENT"] += [e["row"] for e in spec.read_events(folder / "events.jsonl") if e["table"] == "STUDENT" and e["op"] == "upsert"]
            t["EMPLOYMENT"] = [r for p in sorted(folder.glob("employment/*/employment.csv")) for r in spec.read_csv(p, spec.ENCODING[u])]
            sets.append(t)
    else:
        sets = data[name][0].values()
    for t in sets:
        for s in t["STUDENT"]:
            assert re.fullmatch(r"000-\d{4}-\d{4}", s["TEL_NO"]) and re.fullmatch(r"[a-z0-9-]+@example\.invalid", s["EMAIL"])
            assert re.fullmatch(r"([가-힣]{3}|Student)\d{4}", s["STDNT_NM"])
        assert all(re.fullmatch(r"C-\d{4}", c["기업번호"]) and c["기업명"].startswith("가상") for c in t["COMPANY"])
        assert all(r["company_name"] is None or r["company_name"].startswith("가상") for r in t["EMPLOYMENT"])


@pytest.mark.parametrize("univ", UNIVS)
def test_gen05_one_error_per_student(data, univ):
    items = data["ERR"][1]["universities"][univ]["injections"]
    assert sorted(i["id"] for i in items) == [f"VAL-{n:02d}" for n in range(1, 22)]
    students = [i["student"] for i in items if i["student"]]
    assert len(students) == len(set(students)) == 20                 # 기업 오류(VAL-20)만 학생이 없다


@pytest.mark.parametrize("univ", UNIVS)
@pytest.mark.parametrize("name", ("CLEAN", "S1", "ERR"))
def test_expected_quarantine_matches_spec(data, checked, name, univ):
    """기대값의 격리 목록과 설계서의 규칙을 파일에 적용한 결과가 행까지 같다"""
    tables, info = data[name][0][univ], data[name][1]["universities"][univ]
    bad, warnings = checked[name, univ]
    remaining = {t: dict(rows) for t, rows in bad.items()}
    for q in (q for i in info["injections"] for q in i["quarantine"]):
        rows = [c["row_no"] if "row_no" in c else next(n for n, r in enumerate(tables[q["table"]], 1) if all(r[k] == str(v) for k, v in c["key"].items()))
                for c in q["candidates"]]
        found = [n for n in rows if remaining[q["table"]].get(n) == q["reason"]]
        assert len(found) == q["count"] and q["derived"] == (q["reason"] == "PARENT_QUARANTINED"), q
        for n in found:
            del remaining[q["table"]][n]
    assert not any(remaining.values()), remaining
    assert sorted(warnings) == sorted(c["row_no"] for i in info["injections"] for w in i["warnings"] for c in w["candidates"])
    for table, counts in info["tables"].items():
        assert counts["input"] == len(tables[table]) and counts["quarantined"] + counts["derived"] == len(bad[table])
        assert counts["input"] == counts["valid"] + counts["quarantined"] + counts["derived"]


@pytest.mark.parametrize("univ", UNIVS)
@pytest.mark.parametrize("name", ("CLEAN", "S1", "ERR"))
def test_expected_employment_matches_spec(data, checked, name, univ):
    """미리 정한 인원 변화를 더한 값과, 파일에서 다시 센 값이 학과별로 같다"""
    info = data[name][1]["universities"][univ]
    counted = spec.employment_counts(univ, data[name][0][univ], checked[name, univ][0], "2026-12-23")
    expected = {(y, d): c for y, depts in info["employment"].items() for d, c in depts.items()}
    assert expected.keys() == counted.keys()
    for key, counts in expected.items():
        assert {k: v for k, v in counts.items() if v} == dict(counted[key]), key
    assert info["graduate_quarantined"] == spec.graduate_quarantined(univ, data[name][0][univ], checked[name, univ][0]) == (name == "ERR")


@pytest.mark.parametrize("univ", UNIVS)
@pytest.mark.parametrize("name", ("CLEAN", "S1", "ERR"))
def test_references(data, name, univ):
    assert spec.broken_references(data[name][0][univ]) == []


@pytest.mark.parametrize("univ", UNIVS)
def test_spec_check_finds_bad_fields(data, univ, tmp_path):
    """검산이 빈 필수값, 틀린 형식, 다른 대학의 코드를 실제로 찾는지 확인한다"""
    other = 1 - UNIVS.index(univ)
    clean = data["CLEAN"][0][univ]
    changes = [("INTERNSHIP", "표준현장실습", None, "REQUIRED_MISSING"), ("KPI_TARGET", "산식버전", None, "REQUIRED_MISSING"),
               ("GRADE", "SCORE", "구십", "TYPE_INVALID"), ("ADVISOR", "START_DT", "2026-02-30", "TYPE_INVALID"),
               ("LMS_ENROLLMENT", "status", reference.LMS_STATES["COMPLETED"][other], "CODE_UNMAPPED"),
               ("PROGRAM_PARTICIPATION", "status", reference.LMS_STATES["DROPPED"][other], "CODE_UNMAPPED"),
               ("INTERNSHIP", "상태", reference.INTERN_STATES["COMPLETED"][other], "CODE_UNMAPPED"),
               ("COMPANY", "시도", "부산특별자치도", "CODE_UNMAPPED")]
    tables, expected = {t: list(rows) for t, rows in clean.items()}, {}
    for i, (table, column, value, reason) in enumerate(changes):
        tables[table][i] = {**tables[table][i], column: value}
        expected[table, i + 1] = reason
    tables["ADVISOR"].append(tables["ADVISOR"][-1])
    expected["ADVISOR", len(tables["ADVISOR"])] = "DUPLICATE_EXACT"
    # 엑셀은 파일로 저장했다가 다시 읽는다
    (tmp_path / "industry").mkdir()
    (tmp_path / "industry" / "industry.xlsx").write_bytes(write.xlsx_bytes(tables))
    tables |= spec.read_university(tmp_path, univ, databases=())
    bad, _ = spec.quarantine(univ, tables)
    assert {(t, n): reason for t, rows in bad.items() for n, reason in rows.items() if reason != "PARENT_QUARANTINED"} == expected


def test_codes_match_design():
    """같은 분류 안에서 코드가 바뀌면 인원은 같아서 위 검산으로 찾을 수 없다"""
    for index, univ in enumerate(UNIVS):
        for heading, table in (("학적 상태", reference.STATUSES), ("졸업 후 상태", reference.OUTCOMES)):
            assert {c[index]: name for name, c in table.items()} == spec.codes(univ, heading)
    assert {name: (*reference.LMS_STATES[name], *reference.INTERN_STATES[name]) for name in reference.LMS_STATES} == spec.activity_codes()
    assert all(re.fullmatch(r"KR-\d\d", code) for code in reference.SIDO) and len(reference.SIDO) == 17
    names = [name for all_names in reference.SIDO.values() for name in all_names]
    assert len(names) == len(set(names))


def test_scenario_1_numbers(data):
    clean, s1 = data["CLEAN"][1]["universities"], data["S1"][1]["universities"]
    rows = {u: sum(r["survey_year"] == "2026" for r in data["S1"][0][u]["EMPLOYMENT"]) for u in UNIVS}
    assert rows == {"GAON": 723, "NURI": 482}
    reasons = Counter(q["reason"] for u in UNIVS for i in s1[u]["injections"] for q in i["quarantine"])
    assert reasons == {"DUPLICATE_EXACT": 3, "STUDENT_NOT_FOUND": 2}
    assert all(s1[u]["employment"] == clean[u]["employment"] for u in UNIVS)


@pytest.mark.parametrize("univ", UNIVS)
def test_days_match_incremental_rules(outputs, univ):
    """사례의 날짜별 상태와 건수가, 증분 규칙을 하루씩 적용한 결과와 같다"""
    folder = outputs[0] / "DAYS"
    info = json.loads((folder / "expected.json").read_text(encoding="utf-8"))["universities"][univ]
    initial = spec.read_university(folder / univ, univ, databases=("initial/haksa", "initial/lms"))
    events = spec.read_events(folder / univ / "events.jsonl")
    days = [date.fromisoformat(d) for d in info["daily"]]
    for table in ("GRADE", "LMS_ENROLLMENT", "PROGRAM_PARTICIPATION"):
        states, reads, late = spec.collect_days(initial, events, table, days)
        cases = [c for c in info["changes"] if c["table"] == table]
        for day, state in states.items():
            counts = Counter(s for s, _ in state.values())
            assert info["daily"][day][table] == {"valid": counts["유효"], "quarantined": counts["격리"]}, (table, day)
            for c in cases:
                actual, row = state.get(str(next(iter(c["key"].values()))), ("없음", None))
                assert actual == c["days"][day], (c["description"], day)
                if "column" in c:
                    assert float(row[c["column"]]) == c["values"][day], (c["description"], day)
        # 전체 키 대조로만 찾는 행은 5일 늦게 반영된 신규 1건과 정정 1건
        assert late == {str(c["key"]["GRADE_ID"]) for c in cases if "STA-08" in c["tests"]} and len(late) == (2 if table == "GRADE" else 0)
        for c in cases:
            if "STA-04" in c["tests"]:      # 그대로인 격리 행을 매일 다시 읽어야 '새 격리'로 잘못 세는 오류를 찾을 수 있다
                quarantined = [d for d, state in c["days"].items() if state == "격리"]
                assert len(quarantined) == 4 and all(str(c["key"]["GRADE_ID"]) in reads[d] for d in quarantined)


@pytest.mark.parametrize("univ", UNIVS)
def test_days_full_tables(outputs, univ):
    """매일 전체를 읽는 학생, 지도교수 배정, 취업 등록의 날짜별 상태"""
    folder = outputs[0] / "DAYS"
    info = json.loads((folder / "expected.json").read_text(encoding="utf-8"))["universities"][univ]
    initial = spec.read_university(folder / univ, univ, databases=("initial/haksa", "initial/lms"))
    events = spec.read_events(folder / univ / "events.jsonl")
    for table in ("STUDENT", "ADVISOR", "EMPLOYMENT"):
        cases = [c for c in info["changes"] if c["table"] == table]
        assert cases
        for day, counts in info["daily"].items():
            if table == "EMPLOYMENT":
                rows = spec.read_csv(folder / univ / "employment" / day / "employment.csv", spec.ENCODING[univ])
            else:
                rows = spec.full_table(initial[table], events, table, date.fromisoformat(day))
            state, copies = {}, Counter()
            for r in rows:
                key = tuple(r[k] for k in spec.KEYS[table])
                state[key] = r
                copies[key] += 1
            assert counts[table] == {"valid": len(state), "quarantined": 0}, (table, day)
            for c in cases:
                key = tuple(str(v) for v in c["key"].values())
                assert c["days"][day] == ("유효" if key in state else "없음"), (c["description"], day)
                if "column" in c:
                    assert state[key][c["column"]] == c["values"][day], (c["description"], day)
                copies[key] -= c.get("extra_quarantined_rows", {}).get(day, 0)
            assert max(copies.values()) == 1, (table, day)


@pytest.mark.parametrize("univ", UNIVS)
def test_days_end_equals_clean(outputs, data, univ):
    """마지막 날의 원천은 기본 세트와 같다. 수정 시각만 다르다"""
    folder, clean = outputs[0] / "DAYS" / univ, data["CLEAN"][0][univ]
    state = {t: {tuple(r[k] for k in spec.KEYS[t]): r for r in rows}
             for t, rows in spec.read_university(folder, univ, databases=("initial/haksa", "initial/lms")).items()}
    for e in spec.read_events(folder / "events.jsonl"):
        if e["table"] == "EMPLOYMENT":
            continue
        row = {k: None if v is None else str(v) for k, v in e.get("row", e.get("key")).items()}
        key = tuple(row[k] for k in spec.KEYS[e["table"]])
        if e["op"] == "delete":
            del state[e["table"]][key]
        else:
            state[e["table"]][key] = row
    state["EMPLOYMENT"] = {tuple(r[k] for k in spec.KEYS["EMPLOYMENT"]): r
                           for r in spec.read_csv(folder / "employment" / "2026-12-23" / "employment.csv", spec.ENCODING[univ])}
    for table, rows in clean.items():
        def strip(r):
            return {k: v for k, v in r.items() if k not in ("UPD_DT", "updated_at")}
        assert {k: strip(r) for k, r in state[table].items()} == {tuple(r[k] for k in spec.KEYS[table]): strip(r) for r in rows}, table


def test_manifest(outputs):
    files = sorted(outputs[0].rglob("manifest.json"))
    assert len(files) == 2 * (3 + 7)
    for path in files:
        manifest, body = json.loads(path.read_text(encoding="utf-8")), (path.parent / "employment.csv").read_bytes()
        assert manifest["sha256"] == hashlib.sha256(body).hexdigest() and manifest["rows"] == body.count(b"\n") - 1


def test_career_system_gets_one_row_per_student_and_year(outputs):
    """일부러 넣은 중복은 유일 조건이 있는 취업관리 시스템에 넣을 때 뺀다. 가장 늦게 고친 것이 남는다"""
    dropped = {}
    for name in ("CLEAN", "S1", "DAYS"):
        for path in sorted(outputs[0].glob(f"{name}/*/employment/**/employment.csv")):
            univ = path.relative_to(outputs[0]).parts[1]
            rows, (head, *kept) = spec.read_csv(path, spec.ENCODING[univ]), one_per_year(path, spec.ENCODING[univ])
            groups = {}
            for r in rows:
                groups.setdefault((r["student_no"], r["survey_year"]), []).append(r)
            kept = [{c: v or None for c, v in zip(head, r)} for r in kept]
            assert {(r["student_no"], r["survey_year"]) for r in kept} == set(groups) and len(kept) == len(groups)
            for r in kept:
                same = groups[r["student_no"], r["survey_year"]]
                assert {c: v or None for c, v in r.items()} in [{c: v or None for c, v in s.items()} for s in same] and r["updated_at"] == max(s["updated_at"] for s in same)
            if len(rows) > len(kept):
                dropped[path.relative_to(outputs[0]).parent.as_posix()] = len(rows) - len(kept)
    assert dropped == {"S1/GAON/employment": 2, "S1/NURI/employment": 1, **{f"DAYS/{u}/employment/2026-12-{d}": 1 for u in UNIVS for d in (19, 20)}}


def test_does_not_delete_other_folders(tmp_path):
    (tmp_path / "CLEAN").mkdir()
    (tmp_path / "CLEAN" / "my.txt").write_text("x")
    run = subprocess.run([sys.executable, "-m", "generator", "--out", str(tmp_path), "--set", "CLEAN"], cwd=ROOT, capture_output=True, text=True)
    assert run.returncode != 0 and (tmp_path / "CLEAN" / "my.txt").exists()
