"""생성된 파일만 읽어 데이터 설계서의 규칙을 그대로 적용하는 검산. 생성기의 코드와 기대값을 쓰지 않는다.
빠르게 만드는 것보다 규칙과 한 줄씩 비교하기 쉬운 것을 우선한다. 시·도 표기만 생성기의 표를 함께 쓴다."""
import csv
import io
import json
import math
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from openpyxl import load_workbook

from generator.reference import SIDO

DESIGN = (Path(__file__).resolve().parents[2] / "docs" / "01_data-design.md").read_text(encoding="utf-8")
SHEETS = {"기업": "COMPANY", "활동": "COMPANY_ACTIVITY", "현장실습": "INTERNSHIP", "사업목표": "KPI_TARGET"}
ENCODING = {"GAON": "utf-8", "NURI": "cp949"}
LOCAL = {"GAON": "KR-26", "NURI": "KR-48"}
KEYS = {"DEPT": ["DEPT_CD"], "PROFESSOR": ["PROF_NO"], "STUDENT": ["STDNT_NO"], "ADVISOR": ["STDNT_NO", "PROF_NO", "START_DT"], "COURSE": ["COURSE_CD"],
        "GRADE": ["GRADE_ID"], "LMS_COURSE": ["course_id"], "LMS_ENROLLMENT": ["enrollment_id"], "PROGRAM": ["program_id"],
        "PROGRAM_PARTICIPATION": ["participation_id"], "EMPLOYMENT": ["student_no", "survey_year"], "COMPANY": ["기업번호"],
        "COMPANY_ACTIVITY": ["기업번호", "활동일", "활동유형"], "INTERNSHIP": ["실습번호"], "KPI_TARGET": ["연도", "지표코드"]}
OPTIONAL = {"TEL_NO", "EMAIL", "GRADE_YR", "ENTR_QUOTA", "company_name", "work_sido", "employed_on", "END_DT", "GRAD_DT", "completed_at", "협약종료일", "시도", "내용", "기준값", "기준연도", "목표값"}
DATES = {"GRAD_DT", "START_DT", "END_DT", "UPD_DT", "enrolled_on", "completed_at", "updated_at", "employed_on", "협약시작일", "협약종료일", "활동일", "시작일", "종료일"}
NUMBERS = {"ENTR_QUOTA", "GRADE_YR", "ENTR_YR", "CREDIT", "YR", "SCORE", "progress_pct", "year", "survey_year", "연도", "산식버전", "목표값", "기준연도", "기준값"}
STUDENT = {"ADVISOR": "STDNT_NO", "GRADE": "STDNT_NO", "LMS_ENROLLMENT": "student_no", "PROGRAM_PARTICIPATION": "student_no",
           "EMPLOYMENT": "student_no", "INTERNSHIP": "학번"}
SIDO_CODE = {name: code for code, names in SIDO.items() for name in names}


def codes(univ, heading):
    """설계서 4장의 코드 표에서 {원천 코드: 표준 코드}를 읽는다"""
    text = DESIGN[DESIGN.index(f"### {heading}\n"):]
    text = text[:text.index("\n### ", 5)]
    rows = [re.findall(r"`([^`]+)`", line) for line in text.splitlines() if line.startswith("|")]
    return {r[1 + (univ == "NURI")]: r[0] for r in rows if len(r) == 3}


def activity_codes():
    """{표준 상태: (LMS 가온, LMS 누리, 현장실습 가온, 현장실습 누리)}"""
    text = DESIGN[DESIGN.index("### 이수 상태와 시·도\n"):]
    rows = [re.findall(r"`([^`]+)`", line) for line in text[:text.index("\n## ")].splitlines() if line.startswith("|")]
    return {r[0]: tuple(r[1:]) for r in rows if r}


def read_csv(path, encoding="utf-8"):
    return [{k: v or None for k, v in r.items()} for r in csv.DictReader(io.StringIO(path.read_bytes().decode(encoding), newline=""))]


def read_university(folder, univ, databases=("haksa", "lms")):
    tables = {p.stem: read_csv(p) for system in databases for p in sorted((folder / system).glob("*.csv"))}
    if (folder / "employment" / "employment.csv").exists():
        tables["EMPLOYMENT"] = read_csv(folder / "employment" / "employment.csv", ENCODING[univ])
    book = load_workbook(folder / "industry" / "industry.xlsx", read_only=True)
    for sheet in book:
        head = next(sheet.iter_rows(max_row=1, values_only=True))
        # 열 수를 정하지 않으면 끝의 빈 칸이 잘려, 비어 있는 필수값을 찾지 못한다
        rows = sheet.iter_rows(min_row=2, max_col=len(head), values_only=True)
        tables[SHEETS[sheet.title]] = [{k: v.date().isoformat() if isinstance(v, datetime) else None if v is None else str(v) for k, v in zip(head, r, strict=True)}
                                       for r in rows]
    return tables


def is_date(text):
    try:
        return bool(datetime.fromisoformat(text))
    except ValueError:
        return False


def is_number(text):
    try:
        return math.isfinite(float(text))
    except ValueError:
        return False


def quarantine(univ, tables):
    """{표: {행 번호: 사유}}와 경고 목록. 행 번호는 1부터"""
    outcome, status = codes(univ, "졸업 후 상태"), codes(univ, "학적 상태")
    bad = {t: {} for t in tables}
    second = univ == "NURI"
    lms = {c[second] for c in activity_codes().values()}
    allowed = {"LMS_ENROLLMENT": ("status", lms), "PROGRAM_PARTICIPATION": ("status", lms), "STUDENT": ("STATUS_CD", status),
               "EMPLOYMENT": ("outcome_code", outcome), "INTERNSHIP": ("상태", {c[2 + second] for c in activity_codes().values()})}

    def field_error(table, r):
        if any(v is None for k, v in r.items() if k not in OPTIONAL):
            return "REQUIRED_MISSING"
        if table == "STUDENT" and status.get(r["STATUS_CD"]) == "GRADUATED" and not r["GRAD_DT"]:
            return "REQUIRED_MISSING"
        if any(v and (k in DATES and not is_date(v) or k in NUMBERS and not is_number(v)) for k, v in r.items()):
            return "TYPE_INVALID"
        if table == "GRADE" and not 0 <= float(r["SCORE"]) <= 100 or table == "LMS_ENROLLMENT" and not 0 <= float(r["progress_pct"]) <= 100:
            return "RANGE_INVALID"
        if table in allowed and r[allowed[table][0]] not in allowed[table][1]:
            return "CODE_UNMAPPED"
        place = r.get("work_sido") or r.get("시도")
        if place and place not in SIDO_CODE:
            return "CODE_UNMAPPED"

    # 1~3번 검사: 항목, 코드, 중복
    for table, rows in tables.items():
        groups = defaultdict(list)
        for n, r in enumerate(rows, 1):
            if reason := field_error(table, r):
                bad[table][n] = reason
            key = tuple(r[k] for k in KEYS[table])
            if None not in key:
                groups[key].append(n)
        ignored = ("record_id", "updated_at") if table == "EMPLOYMENT" else ()
        for members in groups.values():
            if len(members) == 1:
                continue
            values = {tuple(v for k, v in rows[n - 1].items() if k not in ignored) for n in members}
            if len(values) > 1 or any(n in bad[table] for n in members):
                for n in members:
                    bad[table].setdefault(n, "DUPLICATE_CONFLICT")
            else:
                order = members             # 취업 등록이 아니면 모든 값이 같아 어느 행을 남겨도 같다
                if table == "EMPLOYMENT":
                    order = sorted(members, key=lambda n: (-datetime.fromisoformat(rows[n - 1]["updated_at"]).timestamp(), int(rows[n - 1]["record_id"]), n))
                bad[table].update({n: "DUPLICATE_EXACT" for n in order[1:]})
    # 4번 검사: 부모가 없거나 격리됨
    parents = {"STUDENT": "STDNT_NO", "COMPANY": "기업번호"}
    known = {t: {r[k] for r in tables[t]} for t, k in parents.items()}
    valid = {t: {r[k] for n, r in enumerate(tables[t], 1) if n not in bad[t]} for t, k in parents.items()}
    warnings, people = [], {r["STDNT_NO"]: r for r in tables["STUDENT"]}
    for table, rows in tables.items():
        links = [("STUDENT", STUDENT[table])] if table in STUDENT else []
        links += [("COMPANY", "기업번호")] if table in ("COMPANY_ACTIVITY", "INTERNSHIP") else []
        for n, r in enumerate(rows, 1):
            for parent, column in links:
                if n not in bad[table] and r[column] not in valid[parent]:
                    bad[table][n] = "PARENT_QUARANTINED" if r[column] in known[parent] else f"{parent}_NOT_FOUND"
            if n in bad[table]:
                continue
            # 5번 검사: 업무 규칙
            if table == "INTERNSHIP":
                start = date.fromisoformat(r["시작일"])
                if r["종료일"] < r["시작일"]:
                    bad[table][n] = "PERIOD_INVALID"
                elif int(r["연도"]) != start.year - (start.month <= 2):
                    bad[table][n] = "YEAR_MISMATCH"
            if table == "EMPLOYMENT":
                person = people[r["student_no"]]
                if status[person["STATUS_CD"]] != "GRADUATED":
                    warnings.append(n)
                elif outcome[r["outcome_code"]] == "EXC_FOREIGN" and person["FRGN_YN"] == "N":
                    bad[table][n] = "FOREIGN_CONFLICT"
    return bad, warnings


def employment_counts(univ, tables, bad, as_of):
    """지표 정의서 3장의 순서대로 졸업자를 판정해 {졸업연도: {학과: 인원}}으로 센다"""
    outcome, status = codes(univ, "졸업 후 상태"), codes(univ, "학적 상태")
    found, broken = {}, set()
    for n, r in enumerate(tables["EMPLOYMENT"], 1):
        key = (r["student_no"], r["survey_year"])
        if n not in bad["EMPLOYMENT"]:
            found[key] = r
        elif bad["EMPLOYMENT"][n] != "DUPLICATE_EXACT":
            broken.add(key)
    result = defaultdict(Counter)
    for n, s in enumerate(tables["STUDENT"], 1):
        if status[s["STATUS_CD"]] != "GRADUATED" or n in bad["STUDENT"]:
            continue
        day = date.fromisoformat(s["GRAD_DT"])
        year = str(day.year + (day.month >= 3))
        key, r = (s["STDNT_NO"], year), found.get((s["STDNT_NO"], year))
        code = r and outcome[r["outcome_code"]]
        cutoff = min(f"{year}-12-31", as_of)
        if s["FRGN_YN"] == "Y":
            names = ["excluded"]
        elif key in broken:
            names = ["unknown_quarantined"]
        elif code in (None, "UNKNOWN"):
            names = ["unknown_unregistered"]
        elif code.startswith("EMP_") and r["employed_on"] and r["employed_on"] > cutoff or code == "NOT_EMPLOYED":
            names = ["not_employed"]
        elif code.startswith("EXC_"):
            names = ["excluded"]
        else:
            place = "abroad" if code == "EMP_OVERSEAS" else r["work_sido"] and SIDO_CODE[r["work_sido"]]
            names = ["employed", "sido_unknown" if not place else "local" if place == LOCAL[univ] else "outside"]
        for dept in ("*", s["DEPT_CD"]):
            result[year, dept].update(["graduates", *names])
    return result


def graduate_quarantined(univ, tables, bad):
    """학적 상태는 졸업이지만 격리된 학생. 졸업연도를 알 수 없을 수 있어 대학 전체로만 센다"""
    status = codes(univ, "학적 상태")
    return len({r["STDNT_NO"] for n, r in enumerate(tables["STUDENT"], 1) if n in bad["STUDENT"] and status.get(r["STATUS_CD"]) == "GRADUATED"})


def broken_references(tables):
    """학과, 교수, 교과목, 과정, 프로그램을 잘못 가리키는 값. 생성한 데이터에는 이런 오류를 넣지 않는다"""
    links = (("STUDENT", "DEPT_CD", "DEPT", "DEPT_CD"), ("PROFESSOR", "DEPT_CD", "DEPT", "DEPT_CD"), ("ADVISOR", "PROF_NO", "PROFESSOR", "PROF_NO"),
             ("GRADE", "COURSE_CD", "COURSE", "COURSE_CD"), ("LMS_ENROLLMENT", "course_id", "LMS_COURSE", "course_id"),
             ("PROGRAM_PARTICIPATION", "program_id", "PROGRAM", "program_id"))
    found = [(child, r[column]) for child, column, parent, key in links for known in [{p[key] for p in tables[parent]}]
             for r in tables[child] if r[column] not in known]
    flags = (("STUDENT", "FRGN_YN"), ("PROFESSOR", "EMP_YN"), ("INTERNSHIP", "표준현장실습"))
    return found + [(table, r[column]) for table, column in flags for r in tables[table] if r[column] not in ("Y", "N")]


def collect_days(initial, events, table, days):
    """데이터 설계서 6장의 증분 규칙을 하루씩 적용한다. {날짜: {키: (상태, 행)}}, {날짜: 증분으로 읽은 키}, 전체 키 대조로 읽은 키"""
    stamp = "UPD_DT" if table == "GRADE" else "updated_at"
    key_of = KEYS[table][0]
    events = [e for e in events if e["table"] in (table, "STUDENT")]
    source, students = {r[key_of]: r for r in initial[table]}, {r["STDNT_NO"] for r in initial["STUDENT"]}
    state, last, result, reads, late = {}, None, {}, {}, set()
    for day in days:
        midnight = datetime.combine(day + timedelta(days=1), datetime.min.time())
        while events and datetime.fromisoformat(events[0]["visible_at"]) <= midnight + timedelta(hours=5):
            e = events.pop(0)
            if e["table"] == "STUDENT":
                students.add(e["row"]["STDNT_NO"])
            elif e["op"] == "upsert":
                source[str(e["row"][key_of])] = {k: None if v is None else str(v) for k, v in e["row"].items()}
            else:
                del source[str(e["key"][key_of])]
        begin = datetime.min if last is None else last - timedelta(days=3)
        changed = {k: r for k, r in source.items() if begin <= datetime.fromisoformat(r[stamp]) < midnight}
        reads[day.isoformat()] = set(changed)
        if day.weekday() == 6:
            state = {k: v for k, v in state.items() if k in source}
            missed = {k: r for k, r in source.items() if datetime.fromisoformat(r[stamp]) < begin and (k not in state or state[k][1][stamp] != r[stamp])}
            assert not missed.keys() & changed.keys()
            late |= missed.keys()
            changed |= missed
        rows = {k: v[1] for k, v in state.items()} | changed
        state = {k: ("격리" if r[STUDENT[table]] not in students or table == "GRADE" and not 0 <= float(r["SCORE"]) <= 100 else "유효", r) for k, r in rows.items()}
        result[day.isoformat()], last = dict(state), midnight
    return result, reads, late


def full_table(rows, events, table, day):
    """기준일 다음 날 05시에 본 표 전체"""
    limit = datetime.combine(day + timedelta(days=1), datetime.min.time()) + timedelta(hours=5)
    state = {tuple(r[k] for k in KEYS[table]): r for r in rows}
    for e in events:
        if e["table"] == table and datetime.fromisoformat(e["visible_at"]) <= limit:
            assert e["op"] == "upsert"
            row = {k: None if v is None else str(v) for k, v in e["row"].items()}
            state[tuple(row[k] for k in KEYS[table])] = row
    return list(state.values())


def read_events(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
