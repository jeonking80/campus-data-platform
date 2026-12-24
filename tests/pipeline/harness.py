"""PostgreSQL 하나만 있으면 되는 수집기 시험의 준비. 운영 DB와 LMS는 실제 PostgreSQL, 저장소와 학사 DB는 대역을 쓴다.
로컬에서는 service-db 컨테이너에, CI에서는 TEST_PG_PASSWORD로 지정한 DB에 시험용 데이터베이스를 만들고 끝나면 지운다."""
import hashlib
import io
import json
import os
import secrets
from contextlib import contextmanager
from datetime import date, datetime, timedelta

import openpyxl
import psycopg
import pyarrow.parquet as pq
import pytest

from pipeline import ops, settings
from pipeline.runner import Clock, Runner
from pipeline.sources import KST, SOURCES, Postgres, SourceUnavailable, midnight_after


def admin_login():
    if password := os.environ.get("TEST_PG_PASSWORD"):
        return {"host": "127.0.0.1", "port": int(os.environ.get("TEST_PG_PORT", 5432)), "dbname": "postgres", "user": "postgres", "password": password}
    env = settings.load_env()
    return settings.postgres(env, "SERVICE_PORT", 5434, dbname="postgres", user="postgres", password=env["SERVICE_ADMIN_PASSWORD"])


@pytest.fixture(scope="session")
def pg():
    """시험용 데이터베이스와 계정 2개(운영 DB 계정, LMS 읽기 전용 계정)"""
    name, admin, password = f"test_{secrets.token_hex(4)}", admin_login(), secrets.token_hex(8)
    ops_login = ops.prepare(admin, name, password)
    owner = {**admin, "dbname": name}
    with psycopg.connect(**owner) as con:
        con.execute(f"create role {name}_reader login password '{password}'")
        con.execute(f"grant connect on database {name} to {name}_reader")
        con.execute("""create schema gaon;
            create table gaon.course (course_id int primary key, course_name text);
            create table gaon.program (program_id int primary key, program_name text, year int);
            create table gaon.enrollment (enrollment_id bigint primary key, student_no text, course_id int, enrolled_on date, status text,
              progress_pct int, completed_at timestamptz, updated_at timestamptz not null);
            create table gaon.program_participation (participation_id bigint primary key, student_no text, program_id int, status text, updated_at timestamptz not null)""")
        con.execute(f"grant usage on schema gaon to {name}_reader")
        con.execute(f"grant select on all tables in schema gaon to {name}_reader")
    yield {"owner": owner, "ops": ops_login, "reader": {**admin, "dbname": name, "user": f"{name}_reader", "password": password}}
    with psycopg.connect(**admin, autocommit=True) as con:
        con.execute(f"drop database {name} with (force)")
        con.execute(f"drop role {name}_reader")
        con.execute(f"drop role {name}")


@pytest.fixture
def lms(pg):
    """LMS 원천. 시험마다 비운다"""
    with psycopg.connect(**pg["owner"], autocommit=True, options="-c timezone=Asia/Seoul") as con:
        con.execute("truncate gaon.course, gaon.program, gaon.enrollment, gaon.program_participation, pipeline_run cascade")
        yield con


def enroll(con, key, updated_at, progress=50):
    con.execute("""insert into gaon.enrollment values (%s, '2022010001', 1, '2026-09-01', 'P', %s, null, %s)
                   on conflict (enrollment_id) do update set progress_pct = excluded.progress_pct, updated_at = excluded.updated_at""", (key, progress, updated_at))


class FakeStorage:
    """조건부 쓰기만 흉내 낸 저장소. 실제 저장소의 동작은 로컬 시험에서 확인한다"""
    def __init__(self):
        self.files = {}

    def put_object(self, Bucket, Key, Body, IfNoneMatch):
        assert Bucket == "lake-raw" and IfNoneMatch == "*"
        assert Key not in self.files, "저장된 원본을 덮어씀"
        self.files[Key] = Body

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(self.files[Key])}


class FakeHaksa:
    """학사 DB의 대역. 앞의 failures번은 접속하지 못한다"""
    def __init__(self):
        self.failures, self.calls, self.schema, self.placeholder = 0, 0, "GAON_HAKSA", ":{}"

    @contextmanager
    def snapshot(self):
        self.calls += 1
        if self.failures:
            self.failures -= 1
            raise SourceUnavailable("학사 DB에 접속할 수 없음")
        yield lambda sql, params=(): []

    def moment(self, value):
        return value.replace(tzinfo=None)


class FakeClock(Clock):
    def __init__(self, day):
        self.time, self.waits = midnight_after(day) + timedelta(hours=5), []

    def now(self):
        return self.time

    def sleep(self, seconds):
        self.waits.append(seconds)
        self.time += timedelta(seconds=seconds)


class World:
    """대학 하나의 수집 환경"""
    def __init__(self, pg, inbox, univ="GAON"):
        self.storage, self.haksa, self.clock, self.inbox = FakeStorage(), FakeHaksa(), FakeClock(date(2026, 12, 23)), inbox
        self.ops, self.processed, self.state, self.verdict = ops.Ops(pg["ops"]), [], {}, {}
        self.runner = Runner(settings.universities()[univ], self.ops, self.storage, self.haksa, Postgres(pg["reader"], "gaon"), inbox,
                             self.process, lambda source, day: self.state, self.clock)

    def process(self, source, collected):
        self.processed.append((source, collected))
        result = self.verdict.get(source, "ACCEPTED")
        if isinstance(result, Exception):
            raise result
        return result

    def run(self, source, day):
        self.clock.time = max(self.clock.time, midnight_after(day) + timedelta(hours=5))
        return self.runner.run_source(source, day)

    def last(self, source, day=date(2026, 12, 23)):
        return self.ops.last(self.runner.univ.id, source, day)

    def table(self, name):
        """마지막 수집에서 저장된 표를 [{열: 값}]으로 읽는다"""
        key = [k for k in self.storage.files if k.endswith(f"/{name}.parquet")][-1]
        return pq.read_table(io.BytesIO(self.storage.files[key])).to_pylist()


@pytest.fixture
def world(pg, lms, tmp_path):
    return World(pg, tmp_path)


def kst(*args):
    return datetime(*args, tzinfo=KST)


def employment_csv(rows, encoding="utf-8"):
    (table,) = SOURCES["EMPLOYMENT"]
    return "".join(",".join(map(str, r)) + "\n" for r in (table.columns, *rows)).encode(encoding)


ROWS = [(1, "N22-01234", 2026, "EMP-HI", "가상뷁산업", "경남", "2026-03-02", "2026-06-01T10:00:00+09:00"),
        (2, "N22-01235", 2026, "UNK", "", "", "", "2026-06-01T10:00:01+09:00")]


def put_employment(world, body, **changes):
    folder = world.inbox / world.runner.univ.code / "employment"
    folder.mkdir(parents=True, exist_ok=True)
    manifest = {"file": "employment.csv", "as_of": "2026-12-23", "rows": body.count(b"\n") - 1, "sha256": hashlib.sha256(body).hexdigest(), **changes}
    (folder / "employment.csv").write_bytes(body)
    (folder / "manifest.json").write_text(json.dumps(manifest))


def put_industry(world, body):
    folder = world.inbox / world.runner.univ.code / "industry"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "industry.xlsx").write_bytes(body)


def workbook(change=None):
    book = openpyxl.Workbook()
    book.remove(book.active)
    samples = {"기업": ["C-0001", "가상산업0001", "부산", date(2024, 1, 1), None], "활동": ["C-0001", date(2026, 3, 2), "공동연구", None],
               "현장실습": ["I-00001", "2022010001", "C-0001", 2026, date(2026, 6, 22), date(2026, 8, 16), "수료", "Y"], "사업목표": [2026, "COMPANY_COUNT", 1, 50, 2023, 40]}
    for t in SOURCES["INDUSTRY"]:
        sheet = book.create_sheet(t.source_name)
        sheet.append(list(t.columns))
        sheet.append(samples[t.source_name])
    if change:
        change(book)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
