#!/usr/bin/env python3
"""지표 정의서(02_metric-definitions.md)의 규칙과 예시를 확인하는 참조 계산.

1단계의 집계 SQL과 검산 코드는 main()의 예시를 똑같이 통과해야 한다. 외부 패키지는 쓰지 않는다.
실행: python3 metric_check.py
"""
from collections import Counter
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from itertools import product

EMPLOYED = {"EMP_HEALTH_INS", "EMP_OVERSEAS", "EMP_AGRICULTURE", "EMP_ARTIST", "EMP_FOUNDER", "EMP_FREELANCER"}
EXCLUDED = {"EXC_FURTHER_STUDY", "EXC_MILITARY", "EXC_UNABLE", "EXC_FOREIGN", "EXC_APPROVED"}
MIN_SIZE = 5


def pct(numerator, denominator):
    """백분율. 소수점 둘째 자리에서 반올림(0.5는 올림). 분모가 없으면 None(계산 불가)."""
    if numerator is None or not denominator:
        return None
    return (Decimal(str(numerator)) * 100 / Decimal(str(denominator))).quantize(Decimal("0.1"), ROUND_HALF_UP)


def graduation_year(graduated_on):
    """전년 8월 졸업자와 당해 2월 졸업자가 같은 졸업연도가 된다."""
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
    if record in ("QUARANTINED", "EXC_FOREIGN"):  # 학사는 내국인인데 취업 등록만 외국인이면 충돌로 격리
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
            if o == "EMP_OVERSEAS":
                c["outside"] += 1
            elif sido is None:
                c["sido_unknown"] += 1
            else:
                c["local" if sido == local_sido else "outside"] += 1
    target = c["graduates"] - c["excluded"]
    assert c["employed"] == c["local"] + c["outside"] + c["sido_unknown"]
    return {
        "target": target,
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
    """cells: {칸: (기준 인원, ...)}. 칸의 순서는 미리 정한 고정 순서(학과는 입학정원이 작은 순)여야 한다.
    숨길 칸의 집합과 합계도 숨길지 여부를 돌려준다.

    1) 기준 인원 중 하나라도 1~4명이면 숨긴다. 이런 칸의 수를 k라고 한다.
    2) 숨긴 칸이 있으면 고정 순서대로 보이는 칸을 하나씩 더 숨긴다. 인원을 보고 고르지 않는다.
    3) 더 숨긴 칸의 수를 m이라 할 때, 모든 기준에서 숨긴 칸의 합계가 4k+5m명 이상이면 멈춘다.
       끝까지 안 되면 합계를 숨긴다.
    """
    hidden = {k for k, sizes in cells.items() if any(0 < n < MIN_SIZE for n in sizes)}
    if not hidden:
        return hidden, False
    enough = (MIN_SIZE - 1) * len(hidden)
    for key in [k for k, sizes in cells.items() if k not in hidden and sizes[0] > 0]:
        hidden.add(key)
        enough += MIN_SIZE
        if all(sum(cells[k][i] for k in hidden) >= enough for i in range(len(cells[key]))):
            return hidden, False
    return hidden, True


def count_reversible(cells, options):
    """규칙을 아는 사람이 합계와 보이는 칸을 보고 숨긴 값을 하나로 확정할 수 있는 경우를 모두 센다.

    숨긴 인원의 합이 시험 범위의 최댓값보다 크면 가능한 조합을 다 만들지 못하므로 판정하지 않는다.
    """
    limit = max(row[0] for row in options)
    groups = {}
    for table in product(options, repeat=cells):
        hidden, total_hidden = suppress(dict(enumerate(table)))
        if hidden and all(sum(table[i][b] for i in hidden) <= limit for b in range(len(table[0]))):
            shown = tuple(None if i in hidden else row for i, row in enumerate(table))
            total = None if total_hidden else tuple(map(sum, zip(*table)))
            seen = groups.setdefault((shown, total), {i: [set() for _ in table[0]] for i in hidden})
            for i in hidden:
                for b, n in enumerate(table[i]):
                    seen[i][b].add(n)
    exposed = [key for key, seen in groups.items() if any(len(v) == 1 for values in seen.values() for v in values)]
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
    for key, expected in {"target": 80, "EMP_RATE": D("62.5"), "EMP_INFO_RATE": D("90.0"), "LOCAL_SETTLE_RATE": D("60.0"),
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
    eq("기준값 0은 계산 불가", growth(10, 0), None)

    # 비공개: 값은 (졸업자, 취업대상자, 취업자), 순서는 입학정원이 작은 순
    big = {"C": (3, 3, 2), "B": (12, 10, 9), "A": (40, 35, 20)}
    eq("작은 학과와 고정 순서의 다음 학과", sorted(suppress(big)[0]), ["B", "C"])
    eq("숨길 칸 없음", suppress({"B": (12, 10, 6), "A": (40, 35, 20)}), (set(), False))
    eq("취업자만 적어도 숨김", sorted(suppress({"C": (9, 8, 3), "B": (12, 10, 9), "A": (40, 35, 20)})[0]), ["B", "C"])
    eq("숨긴 합계가 적으면 더 숨김", sorted(suppress({"C": (3, 3, 2), "B": (6, 6, 5), "A": (40, 35, 20)})[0]), ["A", "B", "C"])
    eq("숨길 칸이 모자라면 합계도 숨김", suppress({"A": (3, 3, 2), "B": (4, 4, 1)})[1], True)
    eq("참여·미참여 두 칸은 함께 숨김", len(suppress({"참여": (4, 4, 3), "미참여": (90, 80, 50)})[0]), 2)
    for name, cells, options in (
        ("인원 0~20명, 4칸", 4, [(n,) for n in range(21)]),
        ("인원 0~13명, 5칸", 5, [(n,) for n in range(14)]),
        ("졸업자·취업자 0~12명, 3칸", 3, [(g, e) for g in range(13) for e in range(g + 1)]),
    ):
        total, exposed = count_reversible(cells, options)
        eq(f"역산으로 확정되는 경우 ({name}, 공개 결과 {total:,}가지)", len(exposed), 0)
    print("모든 검사 통과")


if __name__ == "__main__":
    main()
