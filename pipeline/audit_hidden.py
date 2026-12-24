"""소수 집단 비공개(지표 정의서 8장)의 독립 검산. 정의서만 보고 작성했으며, 집계 SQL과 서로 참고하지 않는다.

숨기기 전의 인원은 돌려주거나 출력하지 않는다.
"""
from .audit import EMPLOYED, EXCLUDED, UNKNOWN, academic_year, audit, final_outcome, graduation_year, internship_weight, region

EMPLOYMENT = {"EMP_RATE", "EMP_INFO_RATE"}
LOCAL_EMPLOYMENT = {"LOCAL_EMP_COUNT", "LOCAL_SETTLE_RATE", "LOCAL_EMP_RATE", "OUTSIDE_EMP_RATE", "WEIGHTED_EMP_RATE"}
LMS = {"LMS_COMPLETION_RATE"}
PROGRAM = {"PROGRAM_PART_RATE", "PROGRAM_COMPLETION_RATE"}
INTERNSHIP = {"INTERN_STUDENTS", "INTERN_COMPLETION_RATE", "INTERN_STUDENT_RATE"}
WEIGHTED_INTERNSHIP = {"INTERN_WEIGHTED_RATE"}
PER_ENROLLED = {"PROGRAM_PART_RATE", "INTERN_STUDENT_RATE", "INTERN_WEIGHTED_RATE"}  # 재학생 대비 비율


def is_small(counts):
    return any(1 <= n <= 4 for n in counts)


def hide_cells(cells):
    """cells는 {칸: 확인하는 인원 목록}이고 고정 순서로 들어 있다. (숨길 칸, 합계도 숨기는지)를 돌려준다"""
    hidden = {cell for cell, counts in cells.items() if is_small(counts)}
    if not hidden:
        return set(), False
    minimum = 4 * len(hidden)
    totals = [sum(column) for column in zip(*cells.values())]
    for cell, counts in cells.items():
        if cell in hidden or not any(counts):
            continue
        # 1번에서 숨긴 칸만으로 충분해 보여도 적어도 한 칸은 더 숨긴다. 한 칸만 숨기면 합계에서 빼서 알 수 있다
        hidden.add(cell)
        minimum += 5
        sums = [sum(column) for column in zip(*(cells[c] for c in hidden))]
        if all(n >= minimum for n, total in zip(sums, totals) if total):
            return hidden, False
    return set(cells), True


def hidden(tables, univ, home, as_of, formula):
    """숨겨야 하는 지표의 집합 {(metric_code, ref_year, department_key, segment)}"""
    keys = set(audit(tables, univ, home, as_of, formula))
    current = academic_year(as_of)
    targets = formula.get("internship_departments", {}).get(str(current), {}).get(univ)
    order = sorted(tables["department"], key=lambda d: (d["admission_quota"] is None, d["admission_quota"] or 0, d["department_key"]))
    # 학과마다 학생. 고정 순서로 들어 있다
    members = {d["department_key"]: {s["student_key"] for s in tables["student"] if s["department_key"] == d["department_key"]} for d in order}
    students = {s["student_key"] for s in tables["student"]}
    enrolled = {s["student_key"] for s in tables["student"] if s["status_code"] == "ENROLLED"}
    internships = [i for i in tables["internship"] or [] if i["started_on"] <= as_of and i["student_key"] in students]
    result = set()

    def years(metric):
        return {key[1] for key in keys if key[0] == metric}

    def hide(metrics, year, department="*", segment="*"):
        result.update((metric, year, department, segment) for metric in metrics)

    def hide_all(metrics, year):
        """합계를 숨길 때 그 계열의 모든 칸과 대학 전체를 숨긴다"""
        result.update(key for key in keys if key[0] in metrics and key[1] == year)

    def split(groups, parts):
        """확인하는 학생 집합들을 칸마다 나눠 숨길 칸을 정한다"""
        return hide_cells({cell: [len(group & part) for group in groups] for cell, part in parts.items()})

    # 취업
    graduates = list(graduate_rows(tables, home, as_of, internships))
    for year in years("EMP_RATE"):
        rows = [g for g in graduates if g["year"] == year]

        def who(condition):
            return {g["student_key"] for g in rows if condition(g)}

        everyone = who(lambda g: True)
        informed = who(lambda g: g["outcome"] not in UNKNOWN)
        target = who(lambda g: g["outcome"] not in EXCLUDED)
        employed = who(lambda g: g["outcome"] in EMPLOYED)
        groups = [everyone, informed, target, employed]

        departments, hide_total = split(groups, members)
        for department in departments:
            hide(EMPLOYMENT, year, department)
        if tables["internship"] is not None:
            interned = who(lambda g: g["interned"])
            segments, hide_segment_total = split(groups, {"INTERN": interned, "NO_INTERN": everyone - interned})
            for segment in segments:
                hide({"EMP_RATE"}, year, segment=segment)
            hide_total = hide_total or hide_segment_total

        if is_small(map(len, groups)):
            hide(EMPLOYMENT, year)
        if is_small(map(len, [target, employed, who(lambda g: g["region"] == "LOCAL"), who(lambda g: g["region"] == "OUTSIDE")])):
            hide(LOCAL_EMPLOYMENT, year)
        if hide_total:
            hide_all(EMPLOYMENT | LOCAL_EMPLOYMENT, year)

    # 교육 이수
    for year in years("LMS_COMPLETION_RATE"):
        rows = [e for e in tables["lms_enrollment"] if e["enrolled_on"] <= as_of and academic_year(e["enrolled_on"]) == year]
        groups = list(started_and_completed(rows))
        departments, hide_total = split(groups, members)
        for department in departments:
            hide(LMS, year, department)
        if is_small(map(len, groups)):
            hide(LMS, year)
        if hide_total:
            hide_all(LMS, year)

    # 비교과. 재학생 명부는 진행 중인 학년도에만 있다
    program_year = {p["program_id"]: p["year"] for p in tables["program"]}
    for year in years("PROGRAM_COMPLETION_RATE"):
        joined, completed = started_and_completed([p for p in tables["program_participation"] if program_year[p["program_id"]] == year])
        groups = [joined, completed] + ([enrolled, joined & enrolled] if year == current else [])
        departments, hide_total = split(groups, members)
        for department in departments:
            hide(PROGRAM, year, department)
        if departments & set(targets or []):
            hide(WEIGHTED_INTERNSHIP, year)
        if is_small(map(len, groups)):
            hide(PROGRAM, year)
        if hide_total:
            hide_all(PROGRAM | INTERNSHIP | WEIGHTED_INTERNSHIP, year)

    # 현장실습과 가중 현장실습
    for year in years("INTERN_STUDENTS"):
        rows = [i for i in internships if academic_year(i["started_on"]) == year]
        started, completed = started_and_completed(rows)
        if is_small(map(len, [started, completed] + ([enrolled, completed & enrolled] if year == current else []))):
            hide(INTERNSHIP, year)
        if year == current:
            target = enrolled & set().union(*(members.get(department, set()) for department in targets or []))
            recognized = {i["student_key"] for i in rows if internship_weight(i, formula["internship_weights"]) > 0} & target
            if is_small([len(target), len(recognized)]):
                hide(WEIGHTED_INTERNSHIP, year)

    # 사람 수와 관계없이 정해지는 '계산 불가'는 그대로 둔다
    always_not_computable = {
        key for key in keys if (key[0] in PER_ENROLLED and key[1] != current) or (key[0] in WEIGHTED_INTERNSHIP and not targets)
    }
    return (result & keys) - always_not_computable


def graduate_rows(tables, home, as_of, internships):
    """유효한 졸업자마다 졸업연도, 최종 상태, 지역 구분, 재학 중 현장실습 참여 여부"""
    registrations = {(e["student_key"], e["survey_year"]): e for e in tables["employment"]}
    quarantined = {(g["student_key"], g["graduation_year"]) for g in tables["graduate_outcome"] if g["outcome_code"] == "UNKNOWN_QUARANTINED"}
    first_start = {}
    for i in sorted(internships, key=lambda i: i["started_on"]):
        first_start.setdefault(i["student_key"], i["started_on"])
    for s in tables["student"]:
        if s["status_code"] != "GRADUATED":
            continue
        student, year = s["student_key"], graduation_year(s["graduated_on"])
        registration = registrations.get((student, year))
        outcome = final_outcome(s["is_foreign"], (student, year) in quarantined, registration, year, as_of)
        yield {
            "student_key": student,
            "year": year,
            "outcome": outcome,
            "region": region(outcome, registration and registration["work_sido_code"], home),
            "interned": student in first_start and first_start[student] <= s["graduated_on"],
        }


def started_and_completed(rows):
    """1건 이상 있는 학생과 1건 이상 이수한 학생"""
    return {r["student_key"] for r in rows}, {r["student_key"] for r in rows if r["status_code"] == "COMPLETED"}
