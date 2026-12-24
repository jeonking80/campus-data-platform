#!/usr/bin/env python3
"""지표 정의서(02_metric-definitions.md)의 규칙과 예시를 확인하는 참조 계산.

1단계의 집계 SQL과 검산 코드는 main()의 예시를 똑같이 통과해야 한다. 외부 패키지는 쓰지 않는다.
실행: python3 metric_check.py
"""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from itertools import product

EMPLOYED = {"EMP_HEALTH_INS", "EMP_OVERSEAS", "EMP_AGRICULTURE", "EMP_ARTIST", "EMP_FOUNDER", "EMP_FREELANCER"}
EXCLUDED = {"EXC_FURTHER_STUDY", "EXC_MILITARY", "EXC_UNABLE", "EXC_FOREIGN", "EXC_APPROVED"}
MIN_SIZE = 5


def pct(numerator, denominator):
    """백분율. 소수점 둘째 자리에서 반올림. 정확히 절반이면 0에서 먼 쪽. 분모가 없으면 None(계산 불가)."""
    if numerator is None or not denominator:
        return None
    return (Decimal(str(numerator)) * 100 / Decimal(str(denominator))).quantize(Decimal("0.1"), ROUND_HALF_UP)


def graduation_year(graduated_on):
    """N-1년 3월부터 N년 2월까지의 졸업자가 졸업연도 N이 된다."""
    return graduated_on.year + (graduated_on.month >= 3)


def academic_year(day):
    """학년도: 3월 1일부터 다음 해 2월 말일까지."""
    return day.year - (day.month <= 2)


def outcome(is_foreign, record, employed_on=None, cutoff=None):
    """졸업자 1명의 상태를 하나로 정한다. 위에서부터 먼저 맞는 규칙을 쓴다.

    is_foreign: 학사의 외국인 여부. record: None(등록 없음), 'QUARANTINED'(격리), 표준 코드.
    cutoff: 조사기준일(12월 31일)과 데이터 기준일 중 빠른 날.
    """
    if is_foreign:
        return "EXC_FOREIGN"
    if record in ("QUARANTINED", "EXC_FOREIGN"):  # 학사는 내국인인데 취업 등록만 외국인이면 FOREIGN_CONFLICT 격리
        return "UNKNOWN_QUARANTINED"
    if record in (None, "UNKNOWN"):
        return "UNKNOWN_UNREGISTERED"
    if record in EMPLOYED and employed_on and cutoff and employed_on > cutoff:
        return "NOT_EMPLOYED"
    return record


def employment(people, local_sido):
    """people: (외국인 여부, 취업 등록, 근무지 시·도) 목록."""
    c = Counter()
    for is_foreign, record, sido in people:
        o = outcome(is_foreign, record)
        c["graduates"] += 1
        c["excluded"] += o in EXCLUDED
        c["unknown"] += o.startswith("UNKNOWN")
        if o in EMPLOYED:
            c["employed"] += 1
            if o == "EMP_OVERSEAS":  # 근무지 시·도가 적혀 있어도 지역 외
                c["outside"] += 1
            elif sido is None:
                c["sido_unknown"] += 1
            else:
                c["local" if sido == local_sido else "outside"] += 1
    target = c["graduates"] - c["excluded"]
    assert c["employed"] == c["local"] + c["outside"] + c["sido_unknown"]
    return {
        "people": {"졸업자": c["graduates"], "확보 인원": c["graduates"] - c["unknown"], "취업대상자": target,
                   "취업자": c["employed"], "지역 내": c["local"], "지역 외": c["outside"]},
        "EMP_RATE": pct(c["employed"], target),
        "EMP_INFO_RATE": pct(c["graduates"] - c["unknown"], c["graduates"]),
        "LOCAL_SETTLE_RATE": pct(c["local"], c["employed"]),
        "LOCAL_EMP_RATE": pct(c["local"], target),
        "OUTSIDE_EMP_RATE": pct(c["outside"], target),
        "WEIGHTED_EMP_RATE": pct(Decimal("0.7") * c["local"] + Decimal("0.3") * c["outside"], target),
    }


def intern_weight(started_on, ended_on):
    days = (ended_on - started_on).days + 1
    for weeks, weight in ((12, "1.5"), (8, "1.0"), (4, "0.5")):
        if days >= weeks * 7:
            return Decimal(weight)
    return Decimal(0)


def weighted_interns(rows):
    """rows: (학생, 시작일, 종료일). 학생마다 한 학년도에 가장 큰 가중치 1건만 인정한다."""
    best = {}
    for student, start, end in rows:
        key = (student, academic_year(start))
        best[key] = max(best.get(key, Decimal(0)), intern_weight(start, end))
    return sum(best.values(), Decimal(0))


def achievement(actual, target):
    """actual은 화면에 표시한 실적(비율은 소수 첫째 자리)이다."""
    rate = pct(actual, target)
    if rate is None:
        return None, "계산 불가"
    return rate, "달성" if rate >= 100 else "진행" if rate >= 80 else "미달 주의"


def growth(actual, base):
    return None if actual is None or not base else pct(Decimal(str(actual)) - Decimal(str(base)), base)


def suppress(cells):
    """cells: {칸: (항목별 인원, ...)}. 칸의 순서는 미리 정한 고정 순서(학과는 입학정원이 작은 순)여야 한다.
    숨길 칸의 집합과 합계도 숨길지 여부를 돌려준다.

    1) 항목 중 하나라도 1~4명이면 숨긴다. 이런 칸의 수를 k라고 한다.
    2) 숨긴 칸이 있으면 고정 순서대로 보이는 칸을 하나씩 더 숨긴다. 모든 항목이 0명인 칸은 건너뛴다.
    3) 더 숨긴 칸의 수를 m이라 할 때, 모든 항목에서 숨긴 칸의 합계가 4k+5m명 이상이면 멈춘다.
       전체 합계가 0명인 항목은 확인하지 않는다. 끝까지 안 되면 합계와 모든 칸(0명인 칸도)을 숨긴다.
    1)로 숨긴 합계가 이미 크더라도 적어도 한 칸은 더 숨긴다. 한 칸만 숨기면 합계에서 빼서 알 수 있다.
    """
    hidden = {k for k, sizes in cells.items() if any(0 < n < MIN_SIZE for n in sizes)}
    if not hidden:
        return hidden, False
    items = [i for i, column in enumerate(zip(*cells.values())) if sum(column)]
    enough = (MIN_SIZE - 1) * len(hidden)
    for key in [k for k, sizes in cells.items() if k not in hidden and any(sizes)]:
        hidden.add(key)
        enough += MIN_SIZE
        if all(sum(cells[k][i] for k in hidden) >= enough for i in items):
            return hidden, False
    return set(cells), True


# 대학 전체 지표의 묶음: (계열, 지표, 확인하는 인원)
UNIVERSITY_GROUPS = {
    "취업 기본": ("취업", ("EMP_RATE", "EMP_INFO_RATE"), ("졸업자", "확보 인원", "취업대상자", "취업자")),
    "지역 취업": ("취업", ("LOCAL_EMP_COUNT", "LOCAL_SETTLE_RATE", "LOCAL_EMP_RATE", "OUTSIDE_EMP_RATE", "WEIGHTED_EMP_RATE"),
              ("취업대상자", "취업자", "지역 내", "지역 외")),
    "교육 이수": ("교육 이수", ("LMS_COMPLETION_RATE",), ("수강 학생", "이수 학생")),
    "비교과": ("재학생", ("PROGRAM_PART_RATE", "PROGRAM_COMPLETION_RATE"), ("재학생", "참여 학생", "참여한 재학생", "이수 학생")),
    "현장실습": ("재학생", ("INTERN_STUDENTS", "INTERN_COMPLETION_RATE", "INTERN_STUDENT_RATE"),
             ("재학생", "참여 학생", "수료 학생", "수료한 재학생")),
    "가중 현장실습": ("재학생", ("INTERN_WEIGHTED_RATE",), ("대상 학과 재학생", "인정 이수 학생")),
}


def hidden_university_metrics(people, total_hidden_families=(), program_hidden=(), target_departments=()):
    """대학 전체에서 숨길 지표. people: {묶음: {항목: 인원}}. 건수나 가중치 합이 아니라 학생 수를 넣는다.

    total_hidden_families: 학과별·참여 여부별 처리에서 합계까지 숨긴 계열. 계열의 대학 전체 지표를 모두 숨긴다.
    program_hidden, target_departments: 비교과에서 숨긴 학과와 가중 이수학생 비율의 대상 학과.
    """
    hidden = set()
    for name, (family, metrics, items) in UNIVERSITY_GROUPS.items():
        if name in people and (family in total_hidden_families or any(0 < people[name][i] < MIN_SIZE for i in items)):
            hidden.update(metrics)
    if set(program_hidden) & set(target_departments):
        hidden.add("INTERN_WEIGHTED_RATE")
    return hidden


def count_reversible(cells, options, visible=()):
    """규칙을 아는 사람이 합계와 보이는 칸을 보고 숨긴 값을 하나로 확정할 수 있는 경우를 모두 센다.

    visible: 값이 고정된 큰 칸. 숨긴 인원의 합이 시험 범위의 최댓값보다 크면 가능한 조합을 다 만들지 못하므로 판정하지 않는다.
    합계가 0명으로 공개된 항목은 숨긴 칸도 0명인 것이 당연하므로 확정된 것으로 세지 않는다.
    """
    limit = max(row[0] for row in options)
    groups = {}
    for table in product(options, repeat=cells):
        table += tuple(visible)
        hidden, total_hidden = suppress(dict(enumerate(table)))
        if hidden and all(sum(table[i][b] for i in hidden) <= limit for b in range(len(table[0]))):
            shown = tuple(None if i in hidden else row for i, row in enumerate(table))
            total = None if total_hidden else tuple(map(sum, zip(*table)))
            seen = groups.setdefault((shown, total), {i: [set() for _ in table[0]] for i in hidden})
            for i in hidden:
                for b, n in enumerate(table[i]):
                    seen[i][b].add(n)
    exposed = [key for key, seen in groups.items()
               if any(len(v) == 1 and not (key[1] and key[1][b] == 0) for values in seen.values() for b, v in enumerate(values))]
    return len(groups), exposed


def main():
    def eq(name, actual, expected):
        assert actual == expected, f"실패: {name} (실제 {actual}, 기대 {expected})"
        print(f"통과: {name} = {actual}")

    D = Decimal
    # 예시 1 (문서 3장): 졸업자 100명
    people = ([(False, "EMP_HEALTH_INS", "KR-26")] * 30 + [(False, "EMP_HEALTH_INS", "KR-11")] * 14
              + [(False, "EMP_OVERSEAS", None)] * 2 + [(False, "EMP_FREELANCER", None)] * 4
              + [(False, "EXC_FURTHER_STUDY", None)] * 8 + [(False, "EXC_MILITARY", None)] * 3
              + [(True, "EMP_HEALTH_INS", "KR-26")] * 4 + [(True, None, None)] * 5
              + [(False, "NOT_EMPLOYED", None)] * 20 + [(False, None, None)] * 8 + [(False, "QUARANTINED", None)] * 2)
    eq("예시 1 졸업자 수", len(people), 100)
    eq("예시 1 인원", employment(people, "KR-26")["people"],
       {"졸업자": 100, "확보 인원": 90, "취업대상자": 80, "취업자": 50, "지역 내": 30, "지역 외": 16})
    for key, expected in {"EMP_RATE": D("62.5"), "EMP_INFO_RATE": D("90.0"), "LOCAL_SETTLE_RATE": D("60.0"),
                          "LOCAL_EMP_RATE": D("37.5"), "OUTSIDE_EMP_RATE": D("20.0"), "WEIGHTED_EMP_RATE": D("32.3")}.items():
        eq(f"예시 1 {key}", employment(people, "KR-26")[key], expected)
    everyone = employment([(False, "EMP_HEALTH_INS", "KR-26")] * 10, "KR-26")
    eq("전원 지역 취업 시 취업률", everyone["EMP_RATE"], D("100.0"))
    eq("전원 지역 취업 시 가중 취업률", everyone["WEIGHTED_EMP_RATE"], D("70.0"))
    eq("취업대상자가 없으면 계산 불가", employment([(True, None, None)] * 6, "KR-26")["EMP_RATE"], None)

    # 반올림: 이진 소수나 짝수 반올림을 쓰면 달라지는 값
    eq("반올림 1/16", pct(1, 16), D("6.3"))
    eq("반올림 9/16", pct(9, 16), D("56.3"))
    eq("반올림 209/400", pct(209, 400), D("52.3"))
    # 문서 7장의 정수 계산식이 정확한 값과 같은지
    eq("정수식과 다른 단순 비율", sum((2000 * n + d) // (2 * d) != pct(n, d) * 10 for d in range(1, 301) for n in range(d + 1)), 0)
    eq("정수식과 다른 가중 취업률", sum((200 * (7 * a + 3 * b) + d) // (2 * d) != pct(D(7 * a + 3 * b) / 10, d) * 10
                             for d in range(1, 61) for a in range(d + 1) for b in range(d + 1 - a)), 0)
    eq("정수식과 다른 가중 이수학생 비율", sum((200 * w + d) // (2 * d) != pct(D(w) / 10, d) * 10
                                 for d in range(1, 121) for w in range(0, 15 * d + 1, 5)), 0)

    eq("2025년 3월 졸업", graduation_year(date(2025, 3, 1)), 2026)
    eq("2025년 8월 졸업", graduation_year(date(2025, 8, 20)), 2026)
    eq("2026년 2월 졸업", graduation_year(date(2026, 2, 20)), 2026)
    eq("2027년 2월은 2026학년도", academic_year(date(2027, 2, 28)), 2026)

    s = date(2026, 7, 1)
    for days, expected in ((27, "0"), (28, "0.5"), (55, "0.5"), (56, "1.0"), (83, "1.0"), (84, "1.5")):
        eq(f"현장실습 {days}일 가중치", intern_weight(s, date.fromordinal(s.toordinal() + days - 1)), D(expected))
    eq("한 학년도에 여러 건이면 가장 큰 1건", weighted_interns([
        ("가", date(2026, 3, 2), date(2026, 4, 5)), ("가", date(2026, 7, 1), date(2026, 8, 31)),
        ("가", date(2026, 9, 1), date(2026, 12, 18)), ("나", date(2026, 7, 1), date(2026, 7, 20)),
        ("다", date(2026, 7, 1), date(2026, 8, 31))]), D("2.5"))

    eq("해외취업은 근무지가 적혀 있어도 지역 외",
       employment([(False, "EMP_OVERSEAS", "KR-26")] * 5, "KR-26")["people"]["지역 외"], 5)
    cutoff = date(2025, 12, 31)
    eq("외국인은 등록과 무관하게 제외", outcome(True, "QUARANTINED"), "EXC_FOREIGN")
    eq("취업 등록만 외국인이면 격리", outcome(False, "EXC_FOREIGN"), "UNKNOWN_QUARANTINED")
    eq("조사기준일 당일 취업", outcome(False, "EMP_HEALTH_INS", date(2025, 12, 31), cutoff), "EMP_HEALTH_INS")
    eq("조사기준일 다음 날 취업", outcome(False, "EMP_HEALTH_INS", date(2026, 1, 1), cutoff), "NOT_EMPLOYED")
    eq("취업일이 비어 있으면 취업", outcome(False, "EMP_FREELANCER", None, cutoff), "EMP_FREELANCER")

    eq("달성률 112개/100개", achievement(112, 100), (D("112.0"), "달성"))
    eq("달성률 92.0%/90%", achievement(D("92.0"), 90), (D("102.2"), "달성"))
    eq("달성률 69.0%/90%", achievement(D("69.0"), 90), (D("76.7"), "미달 주의"))
    eq("표시값이 80.0이면 진행", achievement(1599, 2000), (D("80.0"), "진행"))
    eq("목표 0은 계산 불가", achievement(10, 0), (None, "계산 불가"))
    eq("증가율 120→150", growth(150, 120), D("25.0"))
    eq("증가율 60.0%→54.0%", growth(D("54.0"), 60), D("-10.0"))
    eq("음수의 절반은 0에서 먼 쪽 (179.9, 기준 200)", growth(D("179.9"), 200), D("-10.1"))
    eq("기준값 0은 계산 불가", growth(10, 0), None)

    # 비공개: 순서는 입학정원이 작은 순. 항목은 따로 적지 않으면 (졸업자, 취업대상자, 취업자)
    big = {"C": (3, 3, 2), "B": (12, 10, 9), "A": (40, 35, 20)}
    eq("작은 학과와 고정 순서의 다음 학과", sorted(suppress(big)[0]), ["B", "C"])
    eq("숨길 칸 없음", suppress({"B": (12, 10, 6), "A": (40, 35, 20)}), (set(), False))
    eq("취업자만 적어도 숨김", sorted(suppress({"C": (9, 8, 3), "B": (12, 10, 9), "A": (40, 35, 20)})[0]), ["B", "C"])
    eq("숨긴 합계가 적으면 더 숨김", sorted(suppress({"C": (3, 3, 2), "B": (6, 6, 5), "A": (40, 35, 20)})[0]), ["A", "B", "C"])
    eq("숨길 칸이 모자라면 합계도 숨김", suppress({"A": (3, 3, 2), "B": (4, 4, 1)})[1], True)
    eq("참여·미참여 두 칸은 함께 숨김", len(suppress({"참여": (4, 4, 3), "미참여": (90, 80, 50)})[0]), 2)
    eq("확보 인원만 적어도 숨김 (졸업자, 확보 인원, 취업대상자, 취업자)",
       sorted(suppress({"C": (10, 4, 8, 0), "B": (20, 18, 18, 10), "A": (40, 38, 35, 20)})[0]), ["B", "C"])
    eq("첫 항목이 0명이어도 다른 항목이 있으면 더 숨길 대상", sorted(suppress(
        {"X": (0, 6, 0, 2), "Y": (0, 6, 0, 6), "Z": (50, 20, 20, 15), "W": (60, 30, 30, 20)})[0]), ["X", "Y", "Z"])
    eq("모두 0명인 칸은 건너뜀", sorted(suppress({"C": (3, 3, 2), "O": (0, 0, 0), "B": (12, 10, 9), "A": (40, 35, 20)})[0]), ["B", "C"])
    eq("전체가 0명인 항목은 확인하지 않음", suppress({"C": (3, 3, 0), "B": (12, 10, 0), "A": (40, 35, 0)}), ({"B", "C"}, False))

    eq("한 칸만으로 기준을 채워도 한 칸은 더 숨김", sorted(suppress({"C": (4,), "B": (30,), "A": (40,)})[0]), ["B", "C"])
    eq("합계를 숨기면 0명인 칸도 숨김", suppress({"O": (0,), "C": (4,)}), ({"O", "C"}, True))

    # 대학 전체 지표의 묶음
    few = employment([(False, "EMP_HEALTH_INS", "KR-26")] * 46 + [(False, "EMP_HEALTH_INS", "KR-11")] * 2
                     + [(False, "EMP_FREELANCER", None)] * 2 + [(False, "NOT_EMPLOYED", None)] * 30, "KR-26")["people"]
    local = set(UNIVERSITY_GROUPS["지역 취업"][1])
    eq("지역 외 2명이면 지역 취업 지표를 모두 숨김", hidden_university_metrics({"취업 기본": few, "지역 취업": few}) == local, True)
    eq("학과별에서 합계를 숨기면 취업 계열을 모두 숨김", hidden_university_metrics(
        {"취업 기본": few, "지역 취업": few}, total_hidden_families={"취업"}) == local | {"EMP_RATE", "EMP_INFO_RATE"}, True)
    eq("가중치 합 6.0이어도 학생 4명이면 숨김", hidden_university_metrics(
        {"가중 현장실습": {"대상 학과 재학생": 40, "인정 이수 학생": 4}}), {"INTERN_WEIGHTED_RATE"})
    eq("비교과에서 숨긴 학과가 가중 비율의 대상이면 숨김", hidden_university_metrics(
        {"가중 현장실습": {"대상 학과 재학생": 40, "인정 이수 학생": 9}}, program_hidden={"D101"}, target_departments={"D101", "D102"}),
       {"INTERN_WEIGHTED_RATE"})
    # 취업 네 항목으로 가능한 값: 취업자와 제외 대상은 모두 확보 인원에 들어간다
    four = [(g, i, t, e) for g in range(12) for i in range(g + 1) for t in range(g + 1) for e in range(t + 1) if e + g - t <= i]
    scans = (
        ("인원 0~20명, 4칸", 4, [(n,) for n in range(21)], ()),
        ("인원 0~13명, 5칸", 5, [(n,) for n in range(14)], ()),
        ("졸업자·취업자 0~12명, 3칸", 3, [(g, e) for g in range(13) for e in range(g + 1)], ()),
        ("서로 독립인 두 항목 0~20명, 2칸과 공개된 1칸", 2, list(product(range(21), repeat=2)), ((60, 40),)),
        ("취업 네 항목 0~11명, 2칸과 공개된 1칸", 2, four, ((60, 55, 50, 30),)),
    )
    with ProcessPoolExecutor() as pool:
        results = list(pool.map(count_reversible, *zip(*(scan[1:] for scan in scans))))
    for (name, *_), (total, exposed) in zip(scans, results):
        eq(f"역산으로 확정되는 경우 ({name}, 공개 결과 {total:,}가지)", len(exposed), 0)
    print("모든 검사 통과")


if __name__ == "__main__":
    main()
