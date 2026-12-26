"""KPI-01, KPI-03: 사람이 만든 엑셀에 섞인 오류. 파일을 읽는 것부터 행을 가려내는 것까지 실제 코드로 한다.
공개 데모가 보여주는 예시 파일의 검증 결과(web/src/lib/industry-example.json)가 바로 이 결과이다"""
import io
import json
from datetime import date
from pathlib import Path

import openpyxl

from lab import Lab, haksa, student
from pipeline.sources import SOURCES, parse_industry

SAVED = Path(__file__).resolve().parents[2] / "web" / "src" / "lib" / "industry-example.json"
STUDENTS = ["2022010001", "2022010002", "2022010003"]
START, END = date(2024, 1, 1), date(2027, 12, 31)


def term(key, no, firm, start=date(2025, 7, 1), end=date(2025, 8, 29), year=2025):
    return [f"I-{key:05}", no, firm, year, start, end, "수료", "Y"]


# {시트: [(행, 격리되는 이유)]}
ROWS = {
    "기업": [(["C-0001", "가상정밀", "부산", START, END], None), (["C-0002", "가상전자", "경남", START, END], None), (["C-0003", "가상소재", "부산", START, END], ("DUPLICATE_CONFLICT", None)),
           (["C-0003", "가상소재연구소", "울산", START, END], ("DUPLICATE_CONFLICT", None)), (["C-0004", "가상물류", "부산", "#REF!", END], ("TYPE_INVALID", "협약시작일"))],
    "활동": [(["C-0001", date(2026, 3, 9), "공동연구", "시제품 공동 개발"], None), (["C-0002", date(2026, 4, 2), "기술자문", None], None),
           (["C-0003", date(2026, 5, 7), "기술자문", None], ("PARENT_QUARANTINED", "기업번호"))],
    "현장실습": [(term(1, STUDENTS[0], "C-0001"), None), (term(2, STUDENTS[1], "C-0002"), None), (term(3, "2022999999", "C-0001"), ("STUDENT_NOT_FOUND", "학번")),
             (term(4, STUDENTS[2], "C-0002", end=date(2025, 6, 27)), ("PERIOD_INVALID", "종료일"))],
    "사업목표": [([2026, "COMPANY_COUNT", 1, 50, 2023, 40], None), ([2026, "INTERN_STUDENTS", 1, 120, 2023, 96], None)],
}


def test_kpi01_only_wrong_rows_are_quarantined(spark, tmp_path):
    book, tables = openpyxl.Workbook(), SOURCES["INDUSTRY"]
    book.remove(book.active)
    for t in tables:
        sheet = book.create_sheet(t.source_name)
        for row in [t.columns, *(r for r, _ in ROWS[t.source_name])]:
            sheet.append(list(row))
    file = io.BytesIO()
    book.save(file)

    lab = Lab(spark, tmp_path)
    lab.run("HAKSA", **haksa([student(no) for no in STUDENTS]))
    read = parse_industry(file.getvalue()).rows
    result = lab.run("INDUSTRY", **{t.name: [dict(zip(t.columns, r[1:])) for r in read[t.name]] for t in tables})

    found = {"tables": [{"source_table": t.name, "read_count": len(read[t.name]), "valid_count": len(result.valid(t.name)), "quarantined_count": len(result.bad(t.name))} for t in tables],
             "items": [{k: r[k] for k in ("source_table", "row_no", "column_name", "reason_code")} for t in tables
                       for r in sorted(({**b, "source_table": t.name} for b in result.bad(t.name)), key=lambda b: b["row_no"])]}
    want = [(t.name, i, reason) for t in tables for i, (_, reason) in enumerate(ROWS[t.source_name], 1) if reason]
    assert [(r["source_table"], r["row_no"], (r["reason_code"], r["column_name"])) for r in found["items"]] == want
    assert [(t["read_count"], t["valid_count"]) for t in found["tables"]] == [(len(rows), sum(why is None for _, why in rows)) for rows in ROWS.values()]
    assert found == json.loads(SAVED.read_text(encoding="utf-8")), json.dumps(found, ensure_ascii=False)
