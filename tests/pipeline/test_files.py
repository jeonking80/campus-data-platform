"""파일 원천: 취업 CSV(COL-03~05, COL-16)와 산학협력 엑셀(COL-15, COL-17, KPI-02~04)"""
import hashlib
import io
import json
import zipfile
from datetime import date

import openpyxl
import pytest

from harness import ROWS, World, employment_csv, put_employment, put_industry, workbook
from generator import inject, write
from generator.clean import Builder
from generator.reference import UNIVERSITIES
from pipeline import settings
from pipeline.industry import submit
from pipeline.sources import MAX_EXCEL, MAX_UNZIPPED, SOURCES, SourceRejected, parse_employment, parse_industry, text

DAY = date(2026, 12, 23)
def test_col03_cp949(pg, lms, tmp_path):
    world = World(pg, tmp_path, "NURI")
    put_employment(world, employment_csv(ROWS, "cp949"))
    assert world.run("EMPLOYMENT", DAY) == "ACCEPTED"
    first, second = world.table("EMPLOYMENT")
    assert first["company_name"] == "가상뷁산업" and first["work_sido"] == "경남" and first["_row_no"] == 1
    assert second["company_name"] is None and second["employed_on"] is None      # 빈 칸은 NULL


@pytest.mark.parametrize("name, changes, detail", (
    ("COL-04", {"rows": 3}, "행 수가 manifest와 다름"),
    ("COL-05", {"sha256": "0" * 64}, "SHA-256이 manifest와 다름"),
    ("COL-16", {"as_of": "2026-12-22"}, "다른 기준일의 파일")))
def test_bad_manifest_fails(world, name, changes, detail):
    body = employment_csv(ROWS)
    put_employment(world, body, **changes)
    assert world.run("EMPLOYMENT", DAY) == "FAILED"
    run = world.last("EMPLOYMENT")
    assert (run["failure"], run["failure_detail"], run["retries"], world.clock.waits) == ("FILE_REJECTED", detail, 0, [])
    # 받은 파일은 남기고 정제하지 않는다. manifest.json이 없으므로 완성된 원본이 아니다
    assert [k.rsplit("/run=", 1)[1].split("/", 1)[1] for k in world.storage.files] == ["original/employment.csv", "original/manifest.json"]
    assert body in world.storage.files.values() and world.processed == [] and run["collected_at"] is None


def test_truncated_file_fails(world):
    body = employment_csv(ROWS)
    put_employment(world, body[:-20], sha256=hashlib.sha256(body).hexdigest(), rows=2)
    assert world.run("EMPLOYMENT", DAY) == "FAILED"


@pytest.mark.parametrize("body, detail", (
    (employment_csv(ROWS).replace(b"work_sido", b"home_sido"), "열 이름이 양식과 다름"),
    (employment_csv([*ROWS, (3, "N22-01236")]), "3번째 행의 열 수가 다름"),
    (employment_csv(ROWS, "cp949"), "CSV를 읽을 수 없음"),
    (b"", "열 이름이 양식과 다름")))
def test_malformed_csv_is_rejected(body, detail):
    manifest = json.dumps({"rows": max(0, body.count(b"\n") - 1), "sha256": hashlib.sha256(body).hexdigest(), "as_of": "2026-12-23"})
    with pytest.raises(SourceRejected, match=detail):
        parse_employment(body, manifest, "utf-8", DAY)


ONE_ROW = employment_csv(ROWS[:1])


@pytest.mark.parametrize("manifest", ("", "[]", '{"rows": 1}', json.dumps({"rows": True, "sha256": hashlib.sha256(ONE_ROW).hexdigest(), "as_of": "2026-12-23"})))
def test_malformed_manifest_is_rejected(manifest):
    with pytest.raises(SourceRejected, match="manifest.json의 형식이 다름"):
        parse_employment(ONE_ROW, manifest, "utf-8", DAY)


@pytest.mark.parametrize("univ", UNIVERSITIES)
def test_error_set_keeps_every_row(univ):
    """오류 21종이 든 파일도 수집은 되고, 값과 행 번호가 그대로다. 오류를 가려내는 것은 검증 단계의 일이다"""
    builder = Builder(UNIVERSITIES[univ])
    tables, _ = inject.all_errors(builder, builder.build()[0])
    encoding = settings.universities()[univ].employment_encoding
    body = write.csv_bytes(tables["EMPLOYMENT"], encoding)
    manifest = json.dumps({"rows": len(tables["EMPLOYMENT"]), "sha256": hashlib.sha256(body).hexdigest(), "as_of": "2026-12-23"})
    found = {**parse_employment(body, manifest, encoding, DAY).rows, **parse_industry(write.xlsx_bytes(tables)).rows}
    for t in (*SOURCES["EMPLOYMENT"], *SOURCES["INDUSTRY"]):
        assert [r[0] for r in found[t.name]] == list(range(1, len(tables[t.name]) + 1))
        assert [[(v or "").removesuffix(" 00:00:00") for v in r[1:]] for r in found[t.name]] == [[text(v) or "" for v in r.values()] for r in tables[t.name]]


# ── 엑셀 ─────────────────────────────────────────────

def test_same_day_industry_file_is_recollected(world):
    """오늘 승인한 파일이라도 다시 수집하라고 하면 한다"""
    put_industry(world, workbook())
    assert world.runner.run_day(DAY)["INDUSTRY"] == world.runner.run_day(DAY, recollect=["INDUSTRY"])["INDUSTRY"] == "ACCEPTED"
    assert world.runner.run_day(DAY, recollect=["HAKSA"])["INDUSTRY"] == "ACCEPTED"
    assert [s for s, _ in world.processed].count("INDUSTRY") == 3 and world.last("INDUSTRY")["raw_run_id"] is None


def test_col15_no_new_industry_file(world):
    """새 파일이 없는 날은 실패가 아니며, 마지막으로 승인된 파일과 받은 시각을 쓴다"""
    assert world.run("INDUSTRY", date(2026, 12, 21)) == "NO_NEW_FILE" and world.last("INDUSTRY", date(2026, 12, 21)) is None
    put_industry(world, workbook())
    assert world.run("INDUSTRY", date(2026, 12, 22)) == "ACCEPTED"
    first, saved = world.last("INDUSTRY", date(2026, 12, 22)), set(world.storage.files)
    # 학생 명단이 바뀌었을 수 있으므로 같은 파일을 오늘 기준으로 다시 검사한다. 원본은 새로 저장하지 않는다
    assert world.run("INDUSTRY", DAY) == "ACCEPTED" and set(world.storage.files) == saved
    used, (_, collected) = world.ops.accepted(1, "INDUSTRY"), world.processed[-1]
    assert (used["as_of"], used["raw_run_id"], used["file_received_at"], used["collected_at"]) == (DAY, first["run_id"], first["file_received_at"], first["collected_at"])
    assert collected.run_id == used["run_id"] and collected.raw == {"as_of": "2026-12-22", "run_id": first["run_id"]} and collected.files["COMPANY.parquet"]["rows"] == 1
    # 그날 늦게 올라온 파일도 받는다. 한 번 받으면 다시 받지 않는다
    results = [world.runner.run_day(DAY)["INDUSTRY"]]
    put_industry(world, workbook(lambda b: b["활동"].append(["C-0001", date(2026, 4, 1), "기술자문", None])))
    results += [world.runner.run_day(DAY)["INDUSTRY"] for _ in range(2)]
    assert results == ["ACCEPTED"] * 3 and len(world.table("COMPANY_ACTIVITY")) == 2 and world.last("INDUSTRY")["raw_run_id"] is None
    assert [s for s, _ in world.processed].count("INDUSTRY") == 5       # 첫 수집, 다시 검사, 학사 실행 뒤 다시 검사, 다시 검사와 새 파일


def test_rejected_industry_file_leaves_the_last_one_usable(world):
    """KPI-02: 새 파일이 거부된 날에도 마지막 파일을 오늘 기준으로 검사한 결과가 있다"""
    put_industry(world, workbook())
    assert world.run("INDUSTRY", date(2026, 12, 22)) == "ACCEPTED"
    put_industry(world, b"broken")
    assert world.run("INDUSTRY", DAY) == "FAILED" and world.last("INDUSTRY")["failure"] == "FILE_REJECTED"
    assert world.ops.accepted(1, "INDUSTRY")["as_of"] == DAY


@pytest.mark.parametrize("change", (
    lambda b: b.remove(b["활동"]), lambda b: b.create_sheet("메모"), lambda b: b["기업"].cell(1, 3, "지역"),
    lambda b: b["기업"].cell(1, 6, "비고"), lambda b: b["기업"].cell(2, 6, "제목 없는 열"), lambda b: b["사업목표"].delete_cols(6)))
def test_col17_wrong_layout_rejects_file(world, change):
    """KPI-02"""
    put_industry(world, workbook(change))
    assert world.run("INDUSTRY", DAY) == "FAILED"
    run = world.last("INDUSTRY")
    assert run["failure"] == "FILE_REJECTED" and "양식과 다름" in run["failure_detail"] and world.processed == []


def test_broken_excel_is_rejected():
    with pytest.raises(SourceRejected, match="읽을 수 없음"):
        parse_industry(workbook()[:-100])


def test_damaged_sheet_is_rejected():
    """압축은 정상인데 시트의 내용이 깨진 파일. 시트는 나중에 읽히므로 여는 것만으로는 알 수 없다"""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(workbook())) as source, zipfile.ZipFile(out, "w") as target:
        for name in source.namelist():
            target.writestr(name, source.read(name)[:-30 if name == "xl/worksheets/sheet2.xml" else None])
    with pytest.raises(SourceRejected, match="읽을 수 없음"):
        parse_industry(out.getvalue())


def repack(change):
    """양식 파일의 속을 바꾼 엑셀. change: {압축 파일 안의 이름: 내용} -> 바꿀 내용"""
    with zipfile.ZipFile(io.BytesIO(workbook())) as source:
        parts = {name: source.read(name) for name in source.namelist()}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for name, data in {**parts, **change(parts)}.items():
            target.writestr(name, data)
    return out.getvalue()


NOT_ALLOWED = {
    "엑셀이 아님": (lambda: "기업번호,기업명\nC-0001,가상산업".encode(), "읽을 수 없음"),
    "이름만 엑셀인 압축 파일": (lambda: repack(lambda p: {"[Content_Types].xml": b""}), "읽을 수 없음"),
    "매크로": (lambda: repack(lambda p: {"xl/vbaProject.bin": b"macro"}), "매크로"),
    "10MB 초과": (lambda: workbook() + b"\0" * MAX_EXCEL, "10MB"),
    "압축을 풀면 100MB 초과": (lambda: repack(lambda p: {"xl/media/image1.png": bytes(MAX_UNZIPPED)}), "100MB"),
}


@pytest.mark.parametrize("body, reason", NOT_ALLOWED.values(), ids=NOT_ALLOWED)
def test_kpi04_files_not_allowed(tmp_path, body, reason):
    """올리기에서 거부하고, 먼저 받아 둔 파일은 그대로다"""
    first = workbook()
    assert submit(first, "GAON", tmp_path) == {"COMPANY": 1, "COMPANY_ACTIVITY": 1, "INTERNSHIP": 1, "KPI_TARGET": 1}
    with pytest.raises(SourceRejected, match=reason):
        submit(body(), "GAON", tmp_path)
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == {tmp_path / "GAON" / "industry" / "industry.xlsx": first}


def test_kpi03_formula_uses_saved_value():
    """수식이 있는 칸은 엑셀이 마지막으로 계산해 저장한 값을 읽는다. 오류값은 test_excel_details와 정제 시험이 본다"""
    body = repack(lambda p: {"xl/worksheets/sheet4.xml": p["xl/worksheets/sheet4.xml"].replace(b"<v>50</v>", b"<f>25*2</f><v>50</v>")})
    assert openpyxl.load_workbook(io.BytesIO(body))["사업목표"]["D2"].value == "=25*2"
    assert parse_industry(body).rows["KPI_TARGET"] == [(1, "2026", "COMPANY_COUNT", "1", "50", "2023", "40")]


def test_excel_details():
    """빈 줄은 건너뛰고 행 번호는 지킨다. 끝 칸이 비어도 열 수가 같다. 오류값은 문자로 남겨 검증 단계에서 격리한다"""
    def change(book):
        sheet = book["기업"]
        sheet.append([])
        sheet.append(["C-0002", "가상산업0002", None, "#REF!", None])
        sheet.cell(4, 4).data_type = "e"
    company = parse_industry(workbook(change)).rows["COMPANY"]
    assert company == [(1, "C-0001", "가상산업0001", "부산", "2024-01-01 00:00:00", None), (3, "C-0002", "가상산업0002", None, "#REF!", None)]
