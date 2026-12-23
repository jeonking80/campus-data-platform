#!/usr/bin/env python3
"""시험 목록(03_test-scenarios.md)에 빠진 것이 없는지 다른 문서와 대조한다. 실행: python3 check_test_list.py"""
import re
from collections import Counter
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent
proposal, design, metrics, tests = ((DOCS / f).read_text(encoding="utf-8") for f in (
    "00_proposal.md", "01_data-design.md", "02_metric-definitions.md", "03_test-scenarios.md"))
ID = r"\b(?:(?!KR-|SHA-)[A-Z]{2,3}-\d{2}|S\d-\d)\b"  # KR-26(시·도), SHA-256은 시험 번호가 아님


def section(text, start, end):
    return text[text.index(start):text.index(end, text.index(start) + 1)]


def missing(name, expected, actual):
    assert expected, f"{name}: 대조할 항목을 찾지 못함"
    lost = sorted(set(expected) - set(actual))
    assert not lost, f"실패: {name} 누락 {lost}"
    print(f"통과: {name} {len(set(expected))}개")


defined = re.findall(rf"^\| ({ID}) \|", tests, re.M)
repeated = [i for i, n in Counter(defined).items() if n > 1]
assert not repeated, f"실패: 번호 중복 {repeated}"
print(f"통과: 시험 번호 {len(defined)}개, 중복 없음")
missing("본문에서 가리키는 시험 번호", re.findall(ID, tests), defined)

reasons = re.findall(r"`([A-Z_]+)`", section(design, "### 검사 순서", "- 한 행이 여러 검사에"))
missing("격리 사유", reasons, re.findall(r"`([A-Z_]+)`", section(tests, "### 오류 주입 목록", "### 전체 확인")))
codes = re.findall(r"^\| `([A-Z_]+)` \|", section(metrics, "### 지표 목록", "## 2. "), re.M)
missing("지표", codes, re.findall(r"`([A-Z_]+)`", section(tests, "지표마다 분자와 분모", "### 소수 집단 비공개")))

scenarios = re.findall(r"^### 시나리오 (\d)\.", proposal, re.M)
missing("시나리오", scenarios, re.findall(r"^\| (\d)\. .*\| .*[A-Z]", section(tests, "### 시나리오\n", "시나리오 1과 2는"), re.M))
goals = re.findall(r"^\| ([^|]+?) \|", section(proposal, "## 14. 성공 기준", "검산 코드는"), re.M)[1:]  # 표 머리글 제외
missing("성공 기준", goals, re.findall(r"^\| ([^|]+?) \| " + ID, section(tests, "### 성공 기준", "## 17."), re.M))

prefixes = {i.split("-")[0] for i in defined if not re.match(r"S\d", i)}
missing("단계가 정해진 시험 묶음", prefixes, re.findall(r"`([A-Z]{2,3})`", section(tests, "### 단계별 통과 조건", "## 2. ")))
print("모든 대조 통과")
