"""지표의 독립 검산. 지표 정의서만 보고 작성했으며, 집계 SQL과 서로 참고하지 않는다.

소수 집단 비공개(정의서 8장)를 적용하기 전의 값을 돌려준다. 달성률, 증가율, 목표, period_state는 다루지 않는다.
"""
from datetime import date
from decimal import Decimal

EMPLOYED = {"EMP_HEALTH_INS", "EMP_OVERSEAS", "EMP_AGRICULTURE", "EMP_ARTIST", "EMP_FOUNDER", "EMP_FREELANCER"}
EXCLUDED = {"EXC_FURTHER_STUDY", "EXC_MILITARY", "EXC_UNABLE", "EXC_FOREIGN", "EXC_APPROVED"}
UNKNOWN = {"UNKNOWN_UNREGISTERED", "UNKNOWN_QUARANTINED"}
NOT_COMPUTABLE = ("NOT_COMPUTABLE", None, None, None)


def academic_year(day):
    """학년도 N은 N년 3월 1일부터 N+1년 2월 말일까지"""
    return day.year if day.month >= 3 else day.year - 1


def graduation_year(day):
    """졸업연도 N은 N-1년 3월 1일부터 N년 2월 말일까지"""
    return day.year + 1 if day.month >= 3 else day.year


def count(n):
    return "OK", n, None, n


def percent(tenths, d):
    """tenths는 10을 곱한 분자. 정수로만 계산하고, 정확히 절반이면 올린다(정의서 7장)"""
    return Decimal((200 * tenths + d) // (2 * d)) / 10


def rate(n, d):
    return ("OK", n, d, percent(10 * n, d)) if d else NOT_COMPUTABLE


def weighted_rate(tenths, d):
    return ("OK", Decimal(tenths) / 10, d, percent(tenths, d)) if d else NOT_COMPUTABLE


def final_outcome(is_foreign, quarantined, registration, year, as_of):
    """졸업자 1명의 최종 상태. 먼저 맞는 규칙을 쓴다(정의서 3장)"""
    code = registration["outcome_code"] if registration else "UNKNOWN"
    if is_foreign:
        return "EXC_FOREIGN"
    # 뒤의 조건은 FOREIGN_CONFLICT. 유효한 등록이 있는 졸업자는 격리될 수 없다. 격리로 적혀 있으면 정제가 틀린 것이므로 등록을 믿어 차이를 드러낸다
    if (quarantined and registration is None) or code == "EXC_FOREIGN":
        return "UNKNOWN_QUARANTINED"
    if code == "UNKNOWN":
        return "UNKNOWN_UNREGISTERED"
    employed_on = registration["employed_on"] if code in EMPLOYED else None
    if employed_on and employed_on > min(date(year, 12, 31), as_of):
        return "NOT_EMPLOYED"
    return code


def region(outcome, sido, home):
    """취업자의 지역 구분. 해외취업자는 근무지가 적혀 있어도 지역 외"""
    if outcome not in EMPLOYED:
        return None
    if outcome == "EMP_OVERSEAS":
        return "OUTSIDE"
    if not sido:
        return "SIDO_UNKNOWN"
    return "LOCAL" if sido == home else "OUTSIDE"


def internship_weight(internship, weights):
    """현장실습 1건의 가중치(10배). 표준 현장실습학기제로 운영하고 수료한 실습만 인정한다"""
    if not internship["is_standard"] or internship["status_code"] != "COMPLETED" or not internship["ended_on"]:
        return 0
    days = (internship["ended_on"] - internship["started_on"]).days + 1
    reached = [int(minimum) for minimum in weights if days >= int(minimum)]
    return weights[str(max(reached))] if reached else 0


def audit(tables, univ, home, as_of, formula):
    """{(metric_code, ref_year, department_key, segment): (status, numerator, denominator, value)}"""
    current = academic_year(as_of)  # 진행 중인 학년도
    departments = [d["department_key"] for d in tables["department"]]
    department_of = {s["student_key"]: s["department_key"] for s in tables["student"]}
    enrolled = {s["student_key"] for s in tables["student"] if s["status_code"] == "ENROLLED"}
    has_industry = tables["internship"] is not None
    # 산학협력만 앞 기준일의 결과를 쓰는 날에는 오늘의 명단에 없는 학생의 실습이 있을 수 있다
    internships = [i for i in tables["internship"] or [] if i["started_on"] <= as_of and i["student_key"] in department_of]

    result = {}
    result.update(employment_metrics(tables, home, as_of, formula, current, departments, internships, has_industry))
    result.update(education_metrics(tables, as_of, current, departments, department_of, enrolled))
    if has_industry:
        targets = formula.get("internship_departments", {}).get(str(current), {}).get(univ)
        result.update(industry_metrics(tables, as_of, formula, current, department_of, enrolled, internships, targets))
    return result


def employment_metrics(tables, home, as_of, formula, current, departments, internships, has_industry):
    registrations = {(e["student_key"], e["survey_year"]): e for e in tables["employment"]}
    quarantined = {
        (g["student_key"], g["graduation_year"]) for g in tables["graduate_outcome"] if g["outcome_code"] == "UNKNOWN_QUARANTINED"
    }
    first_start = {}  # 학생마다 가장 빠른 실습 시작일
    for i in internships:
        first_start[i["student_key"]] = min(i["started_on"], first_start.get(i["student_key"], i["started_on"]))

    graduates = []
    for s in tables["student"]:
        if s["status_code"] != "GRADUATED":
            continue
        year = graduation_year(s["graduated_on"])
        key = (s["student_key"], year)
        registration = registrations.get(key)
        outcome = final_outcome(s["is_foreign"], key in quarantined, registration, year, as_of)
        start = first_start.get(s["student_key"])
        graduates.append({
            "year": year,
            "department_key": s["department_key"],
            "outcome": outcome,
            "region": region(outcome, registration and registration["work_sido_code"], home),
            "interned": start is not None and start <= s["graduated_on"],
        })

    def employment_rate(rows):
        return rate(sum(g["outcome"] in EMPLOYED for g in rows), sum(g["outcome"] not in EXCLUDED for g in rows))

    def info_rate(rows):
        return rate(sum(g["outcome"] not in UNKNOWN for g in rows), len(rows))

    result = {}
    for year in {g["year"] for g in graduates if g["year"] <= current} | {current}:
        rows = [g for g in graduates if g["year"] == year]
        whole = (year, "*", "*")
        employed = sum(g["outcome"] in EMPLOYED for g in rows)
        target = sum(g["outcome"] not in EXCLUDED for g in rows)  # 취업대상자
        local = sum(g["region"] == "LOCAL" for g in rows)
        outside = sum(g["region"] == "OUTSIDE" for g in rows)
        weights = formula["weighted_employment"]

        result["EMP_RATE", *whole] = employment_rate(rows)
        result["EMP_INFO_RATE", *whole] = info_rate(rows)
        result["LOCAL_EMP_COUNT", *whole] = count(local)
        result["LOCAL_SETTLE_RATE", *whole] = rate(local, employed)
        result["LOCAL_EMP_RATE", *whole] = rate(local, target)
        result["OUTSIDE_EMP_RATE", *whole] = rate(outside, target)
        result["WEIGHTED_EMP_RATE", *whole] = weighted_rate(weights["local"] * local + weights["outside"] * outside, target)
        result["UNREGISTERED_COUNT", *whole] = count(sum(g["outcome"] == "UNKNOWN_UNREGISTERED" for g in rows))
        result["QUARANTINED_COUNT", *whole] = count(sum(g["outcome"] == "UNKNOWN_QUARANTINED" for g in rows))
        result["SIDO_UNKNOWN_COUNT", *whole] = count(sum(g["region"] == "SIDO_UNKNOWN" for g in rows))

        for department in departments:
            members = [g for g in rows if g["department_key"] == department]
            result["EMP_RATE", year, department, "*"] = employment_rate(members)
            result["EMP_INFO_RATE", year, department, "*"] = info_rate(members)
        if has_industry:
            result["EMP_RATE", year, "*", "INTERN"] = employment_rate([g for g in rows if g["interned"]])
            result["EMP_RATE", year, "*", "NO_INTERN"] = employment_rate([g for g in rows if not g["interned"]])
    return result


def education_metrics(tables, as_of, current, departments, department_of, enrolled):
    program_year = {p["program_id"]: p["year"] for p in tables["program"]}
    # (연도, 학생, 이수 여부)
    lms = [
        (academic_year(e["enrolled_on"]), e["student_key"], e["status_code"] == "COMPLETED")
        for e in tables["lms_enrollment"] if e["enrolled_on"] <= as_of
    ]
    programs = [(program_year[p["program_id"]], p["student_key"], p["status_code"] == "COMPLETED") for p in tables["program_participation"]]

    def completion_rate(rows):
        return rate(sum(completed for _, _, completed in rows), len(rows))

    result = {}
    for department in ["*", *departments]:
        def belongs(student):
            return department == "*" or department_of[student] == department

        lms_rows = [r for r in lms if belongs(r[1])]
        for year in {y for y, _, _ in lms} | {current}:
            result["LMS_COMPLETION_RATE", year, department, "*"] = completion_rate([r for r in lms_rows if r[0] == year])

        program_rows = [r for r in programs if belongs(r[1])]
        members = {s for s in enrolled if belongs(s)}
        for year in {y for y, _, _ in programs if y <= current} | {current}:
            rows = [r for r in program_rows if r[0] == year]
            participants = {student for _, student, _ in rows} & members
            # 지난 학년도의 재학생 명부는 없으므로 진행 중인 학년도만 계산한다
            result["PROGRAM_PART_RATE", year, department, "*"] = rate(len(participants), len(members)) if year == current else NOT_COMPUTABLE
            result["PROGRAM_COMPLETION_RATE", year, department, "*"] = completion_rate(rows)
    return result


def industry_metrics(tables, as_of, formula, current, department_of, enrolled, internships, targets):
    """targets는 진행 중인 학년도의 가중 이수학생 비율 대상 학과. 설정이 없으면 None"""
    # 기업의 활동일과 현장실습 시작일
    events = [(a["company_key"], a["held_on"]) for a in tables["company_activity"] if a["held_on"] <= as_of]
    events += [(i["company_key"], i["started_on"]) for i in internships]
    agreements = {}
    for c in tables["company"]:
        if c["agreement_from"]:
            agreements.setdefault(c["company_key"], []).append((c["agreement_from"], c["agreement_to"] or date.max))

    result = {}
    for year in {academic_year(day) for _, day in events} | {current}:
        whole = (year, "*", "*")
        rows = [i for i in internships if academic_year(i["started_on"]) == year]
        completed = [i for i in rows if i["status_code"] == "COMPLETED"]
        companies = {
            company for company, day in events
            if academic_year(day) == year and any(start <= day <= end for start, end in agreements.get(company, []))
        }
        result["COMPANY_COUNT", *whole] = count(len(companies))
        result["INTERN_STUDENTS", *whole] = count(len({i["student_key"] for i in rows}))
        result["INTERN_COMPLETION_RATE", *whole] = rate(len(completed), len(rows))
        result["INTERN_STUDENT_RATE", *whole] = NOT_COMPUTABLE
        result["INTERN_WEIGHTED_RATE", *whole] = NOT_COMPUTABLE
        if year != current:  # 지난 학년도의 재학생 명부는 없다
            continue
        result["INTERN_STUDENT_RATE", *whole] = rate(len({i["student_key"] for i in completed} & enrolled), len(enrolled))
        if targets is not None:
            best = {student: 0 for student in enrolled if department_of[student] in targets}  # 학생마다 가장 큰 1건
            for i in completed:
                if i["student_key"] in best:
                    best[i["student_key"]] = max(best[i["student_key"]], internship_weight(i, formula["internship_weights"]))
            result["INTERN_WEIGHTED_RATE", *whole] = weighted_rate(sum(best.values()), len(best))
    return result
