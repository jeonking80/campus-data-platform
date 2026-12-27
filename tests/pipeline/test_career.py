"""취업관리 시스템의 API에서 수집하기. 정해 둔 응답을 돌려주는 서버를 쓴다. 실제 Laravel과는 tests/local/test_career.py에서 확인한다"""
import json
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from harness import ROWS, employment_csv, put_employment
from pipeline import settings
from pipeline.__main__ import build
from pipeline.career import CareerApi, parse_pages
from pipeline.sources import SOURCES, SourceRejected

DAY = date(2026, 12, 23)
COLUMNS = SOURCES["EMPLOYMENT"][0].columns
RECORDS = [dict(zip(COLUMNS, (v if v != "" else None for v in r))) for r in ROWS]


def page(rows, following=None, **changes):
    return {"university": "GAON", "total": len(RECORDS), "through": 2, "next": following, "rows": rows, **changes}


PAGES = [page(RECORDS[:1], 1), page(RECORDS[1:])]


@pytest.fixture
def api():
    """answers에 넣은 (상태, 내용)을 차례로 답하고 받은 요청을 남긴다"""
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            server.seen.append((self.path, self.headers["Authorization"]))
            status, body = server.answers.pop(0)
            self.send_response(status)
            self.end_headers()
            self.wfile.write(body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode())

        def log_message(self, *args):
            pass
    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.answers, server.seen = [], []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def linked(world, api):
    world.runner.career = CareerApi(api.server_port, "token")
    return world


def test_api_and_csv_store_the_same_rows(linked, api):
    api.answers = [(200, p) for p in PAGES]
    assert linked.run("EMPLOYMENT", DAY) == "ACCEPTED"
    assert api.seen == [("/api/employments?", "Bearer token"), ("/api/employments?after=1&through=2", "Bearer token")]
    received = linked.table("EMPLOYMENT")
    (original,) = [v for k, v in linked.storage.files.items() if k.endswith("/original/employment.jsonl")]
    assert [json.loads(line) for line in original.split(b"\n")] == PAGES and linked.last("EMPLOYMENT")["file_sha256"]
    linked.runner.career = None                 # 설정을 CSV로 되돌린다
    put_employment(linked, employment_csv(ROWS))
    assert linked.run("EMPLOYMENT", DAY) == "ACCEPTED" and linked.table("EMPLOYMENT") == received


def test_api_is_retried_from_the_first_page(linked, api):
    """도중에 실패하면 받은 페이지에 이어 붙이지 않고 처음부터 다시 받는다"""
    api.answers = [(503, b""), (200, PAGES[0]), (500, b""), *((200, p) for p in PAGES)]
    assert linked.run("EMPLOYMENT", DAY) == "ACCEPTED"
    assert linked.last("EMPLOYMENT")["retries"] == 2 and len(linked.table("EMPLOYMENT")) == 2


def test_stopped_api_is_unavailable(linked, api):
    api.shutdown()
    api.server_close()
    assert linked.run("EMPLOYMENT", DAY) == "FAILED"
    assert (linked.last("EMPLOYMENT")["failure"], linked.last("EMPLOYMENT")["retries"]) == ("SOURCE_UNAVAILABLE", 3)


def test_wrong_token_is_not_retried(linked, api):
    api.answers = [(401, {"message": ""})]
    assert linked.run("EMPLOYMENT", DAY) == "FAILED"
    run = linked.last("EMPLOYMENT")
    assert (run["failure"], run["failure_detail"], run["retries"]) == ("FILE_REJECTED", "취업관리 API가 토큰을 거부함", 0) and linked.processed == []


def test_rejected_answer_is_kept(linked, api):
    api.answers = [(200, b"<html>")]
    assert linked.run("EMPLOYMENT", DAY) == "FAILED" and linked.last("EMPLOYMENT")["failure"] == "FILE_REJECTED"
    assert list(linked.storage.files.values()) == [b"<html>"] and linked.processed == []


@pytest.mark.parametrize("pages, detail", (
    ([{}], "응답 형식이 다름"),
    ([page([{k: v for k, v in RECORDS[0].items() if k != "work_sido"}, RECORDS[1]])], "양식과 다름"),
    ([page([{**RECORDS[0], "company_name": ["가"]}, RECORDS[1]])], "양식과 다름"),
    ([page(RECORDS, university="NURI")], "다른 대학"),
    ([PAGES[0], page(RECORDS[1:], university="NURI")], "다른 대학"),
    ([page(RECORDS[:1], total=True)], "양식과 다름"),
    ([PAGES[0], page(RECORDS[1:], through=3)], "전체 건수와 다르거나"),     # 넘기는 동안 끝 번호가 바뀜
    ([page(RECORDS, through=1)], "전체 건수와 다르거나"),                   # 끝 번호보다 뒤의 행
    ([page(RECORDS[:1])], "전체 건수와 다르거나"),                        # 행이 빠짐
    ([PAGES[0], page(RECORDS[1:], total=3)], "전체 건수와 다르거나"),       # 넘기는 동안 전체 건수가 바뀜
    ([PAGES[0]], "전체 건수와 다르거나"),                                  # 도중에 끝남
    ([page(RECORDS, 2)], "전체 건수와 다르거나"),
    ([PAGES[0], page(RECORDS[:1])], "순서대로가 아님")))                    # 같은 행이 두 번
def test_broken_pages_are_rejected(pages, detail):
    with pytest.raises(SourceRejected, match=detail):
        parse_pages("\n".join(map(json.dumps, pages)).encode(), "GAON")


def test_endless_pages_stop_at_the_first_limit(linked, api):
    """다음 페이지가 끝없이 있다고 답해도 처음 받은 끝 번호에서 멈춘다"""
    api.answers = [(200, page(RECORDS[:1], n, through=n + 9)) for n in (3, 6, 9, 12, 15, 18)]
    assert linked.run("EMPLOYMENT", DAY) == "FAILED" and linked.last("EMPLOYMENT")["failure"] == "FILE_REJECTED"
    assert [path for path, _ in api.seen] == ["/api/employments?", *(f"/api/employments?after={n}&through=12" for n in (3, 6, 9))]


def test_each_university_has_its_own_way():
    """API 토큰은 API를 쓰는 대학에만 필요하다"""
    univs = settings.universities()
    env = {k: "x" for k in ("S3_COLLECTOR_ACCESS_KEY", "S3_COLLECTOR_SECRET_KEY", "S3_REFINER_ACCESS_KEY", "S3_REFINER_SECRET_KEY", "ORACLE_READER_PASSWORD",
                            "LMS_READER_PASSWORD", "OPS_PASSWORD")}
    assert build(env, univs["NURI"], None).career is None
    with pytest.raises(KeyError):
        build(env, univs["GAON"], None)
    assert build({**env, "CAREER_API_GAON_PASSWORD": "token"}, univs["GAON"], None).career.token == "token"
