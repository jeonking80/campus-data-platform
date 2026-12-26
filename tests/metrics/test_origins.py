"""화면이 '이 값을 만든 원천'으로 보여주는 목록(web/src/lib/industry.ts)이 실제 계산과 같은지 본다 (KPI-08)"""
import re
from datetime import date
from pathlib import Path

from campus import Campus
from pipeline import metrics

CODE = (Path(__file__).resolve().parents[2] / "web/src/lib/industry.ts").read_text(encoding="utf-8")


def listed():
    def names(text):
        return set(re.findall(r"'([A-Z_]+)'", text))
    groups = {name: names(items) for name, items in re.findall(r"^const (\w+) = \[(.+)\]$", CODE, re.M)}
    return {code: groups.get(sources) or names(sources) for code, sources in re.findall(r"^  (\w+): \{ sources: (\w+|\[.+?\]), formula", CODE, re.M)}


def campus():
    c = Campus()
    for i in range(24):
        c.graduate("EMP_HEALTH_INS" if i % 4 else None, c.home if i % 3 else "KR-11", date(2026, 3, 2))
        p = c.student()
        c.course(p, status="COMPLETED" if i % 2 else "IN_PROGRESS")
        c.program(p, status="COMPLETED" if i % 3 else "ABSENT")
        if i % 2:
            c.intern(p, status="COMPLETED" if i % 3 else "DROPPED")
    return c


def test_원천을_비우면_그_원천으로_만든_지표만_바뀐다(monkeypatch):
    for name in ("audit", "_compare"):
        monkeypatch.setattr(metrics, name, lambda *args: {})     # 학생 없는 실습처럼 실제로는 없는 상태를 만들므로 검산은 끈다
    def values(emptied=None):
        c = campus()
        for table, source in metrics.TABLES.items():
            if source == emptied:
                c.rows[table] = []
        return {code: (r["status"], r["value"]) for (v, code, year, dept, segment), r in c.metrics().items() if (v, year, dept, segment) == (1, 2026, "*", "*")}

    whole, want = values(), listed()
    assert len(want) == 15 and all(whole[code][0] == "OK" and whole[code][1] for code in want), whole
    used = {code: set() for code in want}
    for source in set(metrics.TABLES.values()):
        left = values(source)
        for code in want:
            if left.get(code) != whole[code]:
                used[code].add(source)
    assert used == want
