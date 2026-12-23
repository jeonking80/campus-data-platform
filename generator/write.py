"""원천별 파일로 저장한다. 같은 입력이면 어느 PC에서나 바이트까지 같은 파일이 나와야 한다."""
import csv
import hashlib
import io
import json
import re
import zipfile
from datetime import date, datetime

from openpyxl import Workbook

from .reference import AS_OF

HAKSA = ("DEPT", "PROFESSOR", "STUDENT", "ADVISOR", "COURSE", "GRADE")
LMS = ("LMS_COURSE", "LMS_ENROLLMENT", "PROGRAM", "PROGRAM_PARTICIPATION")
SHEETS = {"COMPANY": "기업", "COMPANY_ACTIVITY": "활동", "INTERNSHIP": "현장실습", "KPI_TARGET": "사업목표"}


def plain(value):
    if isinstance(value, datetime):
        return value.isoformat(sep=" ", timespec="seconds")
    if isinstance(value, date):
        return value.isoformat()
    return "" if value is None else value


def csv_bytes(rows, encoding="utf-8"):
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(rows[0])
    writer.writerows([plain(v) for v in r.values()] for r in rows)
    return out.getvalue().encode(encoding)


def xlsx_bytes(tables):
    book = Workbook(write_only=True)
    for table, title in SHEETS.items():
        sheet = book.create_sheet(title)
        sheet.append(list(tables[table][0]))
        for row in tables[table]:
            sheet.append(list(row.values()))
    raw = io.BytesIO()
    book.save(raw)
    # 엑셀 파일에는 저장한 시각이 들어가므로 고정한다. 압축 결과는 라이브러리마다 달라 압축하지 않는다
    fixed = io.BytesIO()
    with zipfile.ZipFile(raw) as source, zipfile.ZipFile(fixed, "w", zipfile.ZIP_STORED) as target:
        for name in sorted(source.namelist()):
            data = source.read(name)
            if name == "docProps/core.xml":
                data = re.sub(rb"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", b"2026-12-16T09:00:00Z", data)
            target.writestr(zipfile.ZipInfo(name, (2026, 12, 16, 9, 0, 0)), data)
    return fixed.getvalue()


def json_bytes(value, **kwargs):
    return (json.dumps(value, ensure_ascii=False, default=plain, **kwargs) + "\n").encode("utf-8")


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def write_employment(folder, rows, encoding, as_of):
    data = csv_bytes(rows, encoding)
    save(folder / "employment.csv", data)
    save(folder / "manifest.json", json_bytes({"file": "employment.csv", "as_of": as_of, "rows": len(rows), "sha256": hashlib.sha256(data).hexdigest()}, indent=2))


def write_databases(folder, tables):
    for system, names in (("haksa", HAKSA), ("lms", LMS)):
        for name in names:
            save(folder / system / f"{name}.csv", csv_bytes(tables[name]))


def write_university(folder, tables, encoding):
    write_databases(folder, tables)
    write_employment(folder / "employment", tables["EMPLOYMENT"], encoding, AS_OF)
    save(folder / "industry" / "industry.xlsx", xlsx_bytes(tables))
