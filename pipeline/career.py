"""취업관리 시스템의 API에서 취업 정보 전체를 받는다. 명세는 docs/05_career-api.md.
CSV와 같은 항목을 같은 순서로 받으므로 뒤의 검증과 정제는 어느 쪽으로 받았는지 구분하지 않는다."""
import http.client
import json
from datetime import datetime
from urllib.parse import urlencode

from .sources import KST, SOURCES, Extract, ReceivedFile, SourceRejected, SourceUnavailable, text


class CareerApi:
    def __init__(self, port, token):
        self.port, self.token = port, token

    def receive(self):
        """모든 페이지를 받은 그대로, 한 줄에 하나씩 이어 붙인다. 내용은 원본을 남긴 뒤 parse_pages가 검사한다"""
        pages, after, limit = [], 0, None
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            while True:
                pages.append(self._page(connection, {"after": after, "through": limit} if after else {}))
                following, through = _next(pages[-1])
                limit = limit or through                    # 처음 받은 끝 번호를 바꾸지 않는다
                if following is None or not after < following < limit:
                    break
                after = following
        except (OSError, http.client.HTTPException) as e:
            raise SourceUnavailable("취업관리 API에 접속할 수 없거나 도중에 끊어짐") from e
        finally:
            connection.close()
        return ReceivedFile("employment.jsonl", b"\n".join(pages), datetime.now(KST))

    def _page(self, connection, query):
        connection.request("GET", f"/api/employments?{urlencode(query)}", headers={"Authorization": f"Bearer {self.token}", "Accept": "application/json"})
        response = connection.getresponse()
        body = response.read()
        if response.status == 429 or response.status >= 500:
            raise SourceUnavailable(f"취업관리 API가 {response.status}로 답함")
        if response.status != 200:
            raise SourceRejected("취업관리 API가 토큰을 거부함" if response.status == 401 else f"취업관리 API가 {response.status}로 답함")
        return body


def _next(body):
    """다음 페이지가 시작하는 곳. 형식이 다르면 더 받지 않는다"""
    try:
        page = json.loads(body)
        found = page["next"], page["through"]
    except (ValueError, KeyError, TypeError):
        return None, None
    return found if all(type(v) is int for v in found) else (None, None)


def parse_pages(body, univ):
    """빠지거나 겹친 행이 있으면 전체를 거부한다"""
    (table,) = SOURCES["EMPLOYMENT"]
    try:
        pages = [json.loads(line) for line in body.split(b"\n")]
        owners, sizes, following = {p["university"] for p in pages}, [(p["total"], p["through"]) for p in pages], pages[-1]["next"]
        records = [r for p in pages for r in p["rows"]]
        numbers = [r["record_id"] for r in records]
        right = all(set(r) == set(table.columns) and all(v is None or type(v) in (str, int) for v in r.values()) for r in records) and all(type(n) is int for n in (*numbers, *sizes[0]))
    except (ValueError, KeyError, TypeError) as e:
        raise SourceRejected("취업관리 API의 응답 형식이 다름") from e
    if not right:
        raise SourceRejected("취업관리 API의 항목이 양식과 다름")
    if owners != {univ}:
        raise SourceRejected("다른 대학의 자료를 받음. 토큰을 확인해야 함")
    if following is not None or set(sizes) != {(len(records), sizes[0][1])} or any(b <= a for a, b in zip(numbers, numbers[1:])) or max(numbers, default=0) > sizes[0][1]:
        raise SourceRejected("받은 행이 전체 건수와 다르거나 순서대로가 아님")
    return Extract({table.name: [(i, *(text(r[c]) for c in table.columns)) for i, r in enumerate(records, 1)]})
