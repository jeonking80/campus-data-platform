"""Neon의 HTTPS용 SQL 주소를 흉내 낸 서버. 문장은 실제 PostgreSQL에서 실행한다. 로컬 주소라 HTTPS 대신 HTTP를 쓴다.
요청의 모양과 소유자 역할의 권한(슈퍼유저가 아니고 RLS만 우회)을 Neon에 맞췄다. 실제 Neon은 tests/local/test_neon.py에서 확인한다."""
import json
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import psycopg

from pipeline.neon import Neon


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.server.broken:
            return self.answer(*self.server.broken)
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.sizes.append(len(body))
        assert self.path == "/sql" and self.headers["Neon-Raw-Text-Output"] == self.headers["Neon-Array-Mode"] == "true"
        status, answer = 200, []
        with psycopg.connect(self.headers["Neon-Connection-String"], autocommit=True) as con:
            # 문장마다 따로 준비해 실행한다. 한 문장 자리에 여러 문장을 넣으면 Neon처럼 거부된다. 커밋할 때 검사하는 제약의 오류도 같은 모양이다
            for q in [{"query": "begin", "params": []}, *json.loads(body)["queries"], {"query": "commit", "params": []}]:
                r = con.pgconn.exec_params(q["query"].encode(), [p if p is None else p.encode() for p in q["params"]])
                if r.status not in (psycopg.pq.ExecStatus.TUPLES_OK, psycopg.pq.ExecStatus.COMMAND_OK):
                    field = psycopg.pq.DiagnosticField
                    status, answer = 400, {"message": r.error_field(field.MESSAGE_PRIMARY).decode(), "code": r.error_field(field.SQLSTATE).decode()}
                    break
                answer.append({"fields": [{"name": r.fname(i).decode()} for i in range(r.nfields)],
                               "rows": [[None if (v := r.get_value(i, j)) is None else v.decode() for j in range(r.nfields)] for i in range(r.ntuples)]})
            else:
                answer = {"results": answer[1:-1]}
        if self.server.lose_answer:
            return self.connection.close()
        data = json.dumps(answer).encode()
        self.answer(status, data, len(data))

    def answer(self, status, data, length):
        self.send_response(status)
        self.send_header("Content-Length", str(length))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


@contextmanager
def serve(url):
    """url: 소유자의 접속 주소"""
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.sizes, server.lose_answer, server.broken = [], False, None
    threading.Thread(target=server.serve_forever, daemon=True).start()
    neon = Neon(url)
    neon.endpoint, neon.server = f"http://127.0.0.1:{server.server_port}/sql", server
    try:
        yield neon
    finally:
        server.shutdown()
        server.server_close()
