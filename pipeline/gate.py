"""대조와 중단 기준 (데이터 설계서 7장). 건수만 받아 판단한다."""
from dataclasses import dataclass


class Mismatch(Exception):
    """대조가 맞지 않음. 행을 잃어버렸거나 두 번 센 것이므로 운영자가 승인할 수 없다"""


class RefineFailed(Exception):
    """정제 작업이 끝까지 실행되지 않음. 문구에 원래 값을 넣지 않는다"""


@dataclass(frozen=True)
class Limit:
    quarantine: tuple | None    # (비율 %, 건수). 비율 초과이면서 건수 이상이면 중단. None이면 1건만 있어도 중단
    drop: tuple                 # (비율 %, 건수). 유효한 전체 건수의 급감


PERSON, DETAIL, INDUSTRY, REFERENCE = Limit((5, 10), (20, 50)), Limit((5, 50), (20, 500)), Limit((5, 10), (20, 20)), Limit(None, (20, 3))
# 기업은 60~90곳뿐이고 활동과 현장실습의 부모다. 기업 때문에 빠진 활동과 실습은 파생 격리라 비율에 들어가지 않으므로 여기서 더 일찍 멈춘다
PARENT = Limit((5, 5), (20, 10))
LIMITS = {
    "STUDENT": PERSON, "ADVISOR": PERSON, "EMPLOYMENT": PERSON,
    "GRADE": DETAIL, "LMS_ENROLLMENT": DETAIL, "PROGRAM_PARTICIPATION": DETAIL,
    "COMPANY": PARENT, "COMPANY_ACTIVITY": INDUSTRY, "INTERNSHIP": INDUSTRY,
    "DEPT": REFERENCE, "PROFESSOR": REFERENCE, "COURSE": REFERENCE, "LMS_COURSE": REFERENCE, "PROGRAM": REFERENCE, "KPI_TARGET": REFERENCE,
}
COUNTS = ("read", "loaded", "cause", "derived", "reread", "valid", "quarantined", "previous_valid", "previous_quarantined", "new_valid", "new_quarantined",
          "deleted_valid", "deleted_quarantined", "valid_to_quarantined", "quarantined_to_valid", "warnings")
YEAR_COUNTS = ("read", "loaded", "cause", "derived", "reread")      # 취업 등록은 조사연도별로도 센다


def reconcile(table, c, saved, previous):
    """saved: 원본에 저장한 행 수. previous: 직전 승인 실행에 기록한 건수. 최초 실행이면 None"""
    before = previous or {"valid": 0, "quarantined": 0}
    checks = {
        "원본 행 수": c["read"] == saved,
        "수집": c["read"] == c["loaded"] + c["cause"] + c["derived"] + c["reread"],
        "어제 상태": (c["previous_valid"], c["previous_quarantined"]) == (before["valid"], before["quarantined"]),
        "유효 상태": c["valid"] == c["previous_valid"] + c["new_valid"] - c["deleted_valid"] - c["valid_to_quarantined"] + c["quarantined_to_valid"],
        "격리 상태": c["quarantined"] == c["previous_quarantined"] + c["new_quarantined"] + c["valid_to_quarantined"] - c["quarantined_to_valid"] - c["deleted_quarantined"],
        "유효 행과 키": c["valid_rows"] == c["valid"],
    }
    if table == "EMPLOYMENT":
        years = c["years"]
        checks["조사연도별 합계"] = all(sum(y[n] for y in years) == c[n] for n in YEAR_COUNTS)
        # 두 해의 오차가 서로 지워지면 합계만으로는 찾을 수 없다
        checks["조사연도마다"] = all(y["read"] == y["loaded"] + y["cause"] + y["derived"] + y["reread"] for y in years) and len({y["survey_year"] for y in years}) == len(years)
    if wrong := [name for name, ok in checks.items() if not ok]:
        raise Mismatch(f"{table}: {', '.join(wrong)} 대조가 맞지 않음")


def exceeds(count, total, limit):
    """비율은 초과, 건수는 이상. 소수로 바꾸지 않고 정수로 비교한다. 분모가 0이면 0%다"""
    percent, least = limit
    return total > 0 and count * 100 > percent * total and count >= least


def blocked(table, c, first):
    """중단해야 하는 이유. 없으면 빈 목록"""
    limit, reasons, fresh = LIMITS[table], [], c["read"] - c["reread"]
    if limit.quarantine is None:
        if bad := c["cause"] + c["derived"]:
            reasons.append(f"{table}: 기준 정보 {bad}건 격리")
    elif exceeds(c["cause"], fresh, limit.quarantine):
        reasons.append(f"{table}: {fresh}건 중 {c['cause']}건 격리")
    lost = c["previous_valid"] - c["valid"]
    if not first and exceeds(lost, c["previous_valid"], limit.drop):
        reasons.append(f"{table}: 유효 {c['previous_valid']}건에서 {c['valid']}건으로 감소")
    return reasons
