"""COL-02: Oracle 자료형이 파이썬으로 넘어올 때의 모양. 수집기의 변환 규칙이 이 결과를 전제로 한다"""
import datetime as dt
from decimal import Decimal

import oracledb
import pytest

from conftest import ENV

pytestmark = pytest.mark.local


@pytest.fixture(scope="module")
def cur():
    dsn = f"127.0.0.1:{ENV.get('ORACLE_PORT', '1521')}/FREEPDB1"
    with oracledb.connect(user="system", password=ENV["ORACLE_ADMIN_PASSWORD"], dsn=dsn) as con, con.cursor() as c:
        # 접속이 끝나면 사라지는 임시 테이블만 쓴다
        c.execute("""create private temporary table ora$ptt_types (
            id number(10), dept_cd char(6), name varchar2(60 char), note varchar2(10),
            score number(5,2), upd_dt date) on commit preserve definition""")
        c.execute("""insert into ora$ptt_types values
            (1, 'D01', '김가온', '', 87.35, to_date('2026-12-23 23:59:59', 'YYYY-MM-DD HH24:MI:SS'))""")
        c.execute("""insert into ora$ptt_types values
            (2, 'D01234', '뷁누리', null, 0.1, to_date('2026-12-24 00:00:00', 'YYYY-MM-DD HH24:MI:SS'))""")
        yield c


def test_char_is_padded(cur):
    assert cur.execute("select dept_cd from ora$ptt_types where id = 1").fetchone() == ("D01   ",)
    assert cur.execute("select rtrim(dept_cd) from ora$ptt_types where id = 1").fetchone() == ("D01",)


def test_empty_string_is_null(cur):
    assert cur.execute("select count(*) from ora$ptt_types where note is null").fetchone() == (2,)


def test_korean_is_kept(cur):
    assert [n for n, in cur.execute("select name from ora$ptt_types order by id")] == ["김가온", "뷁누리"]


def test_number_is_exact(cur):
    """기본값은 실수(float)로 바뀌므로 Decimal로 받도록 지정해야 한다"""
    assert isinstance(cur.execute("select score from ora$ptt_types where id = 1").fetchone()[0], float)
    before, oracledb.defaults.fetch_decimals = oracledb.defaults.fetch_decimals, True
    try:
        rows = cur.connection.cursor().execute("select score from ora$ptt_types order by id").fetchall()
    finally:
        oracledb.defaults.fetch_decimals = before
    assert rows == [(Decimal("87.35"),), (Decimal("0.1"),)]


def test_date_has_time_but_no_zone(cur):
    """DATE에는 시간대가 없다. 수집기가 한국 시간으로 해석한다. 24시 정각은 다음 기준일이다(COL-12)"""
    end = dt.datetime(2026, 12, 24)
    rows = cur.execute("select id, upd_dt from ora$ptt_types where upd_dt < :1", [end]).fetchall()
    assert rows == [(1, dt.datetime(2026, 12, 23, 23, 59, 59))] and rows[0][1].tzinfo is None
