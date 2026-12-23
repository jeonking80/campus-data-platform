"""운영 DB: 실행 기록과 잠금. 준비: uv run python -m pipeline.ops"""
import secrets
from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from . import settings
from .sources import SOURCES

NAME = "pipeline_ops"
LOCK_CLASS = 20261       # 다른 용도의 권고 잠금과 겹치지 않게 하는 번호


class Ops:
    def __init__(self, login):
        self.login = login

    def _connect(self):
        return psycopg.connect(**self.login, autocommit=True, row_factory=dict_row)

    def _one(self, query, params):
        with self._connect() as con:
            return con.execute(query, params).fetchone()

    @contextmanager
    def lock(self, university_id, source):
        """대학과 원천 단위의 잠금. 기준일이 달라도 하나만 실행한다. 이미 실행 중이면 False.
        접속이 끊기면 DB가 잠금을 풀기 때문에, 프로그램이 죽어도 잠긴 채 남지 않는다"""
        with self._connect() as con:
            number = university_id * 100 + list(SOURCES).index(source)
            if not con.execute("select pg_try_advisory_lock(%s, %s) ok", (LOCK_CLASS, number)).fetchone()["ok"]:
                yield False
                return
            # 잠금을 얻었는데 실행 중인 기록이 있으면 도중에 죽은 실행이다
            con.execute("""update pipeline_run set status = 'FAILED', failure = 'INTERRUPTED', finished_at = now()
                           where university_id = %s and source = %s and status = 'RUNNING'""", (university_id, source))
            yield True

    def start(self, university_id, source, as_of, now, range_from, key_check):
        run_id = f"{now:%Y%m%dT%H%M%S}-{secrets.token_hex(4)}"
        self._one("""insert into pipeline_run (run_id, university_id, source, as_of, started_at, range_from, key_check)
                     values (%s, %s, %s, %s, %s, %s, %s) returning run_id""", (run_id, university_id, source, as_of, now, range_from, key_check))
        return run_id

    def update(self, run_id, **values):
        names = sql.SQL(", ").join(sql.SQL("{} = {}").format(sql.Identifier(k), sql.Placeholder(k)) for k in values)
        query = sql.SQL("update pipeline_run set {} where run_id = {} and status = 'RUNNING' returning run_id").format(names, sql.Placeholder("_id"))
        if self._one(query, {**values, "_id": run_id}) is None:
            raise RuntimeError("이미 끝난 실행은 고칠 수 없습니다")

    def get(self, run_id):
        return self._one("select * from pipeline_run where run_id = %s", (run_id,))

    def last(self, university_id, source, as_of):
        """그 기준일의 마지막 실행"""
        return self._one("""select * from pipeline_run where university_id = %s and source = %s and as_of = %s
                            order by seq desc limit 1""", (university_id, source, as_of))

    def accepted(self, university_id, source, before=None, all_keys=False):
        """가장 최근 기준일의 승인된 실행. before를 주면 그 기준일보다 앞에서 찾는다.
        all_keys는 원천의 모든 행을 확인한 실행만 찾는다. 전체 키 대조를 했거나, 범위의 시작이 없는 최초 실행이다"""
        return self._one("""select * from pipeline_run where university_id = %s and source = %s and status = 'ACCEPTED'
                            and (%s::date is null or as_of < %s) and (not %s or key_check or range_from is null)
                            order by as_of desc, seq desc limit 1""", (university_id, source, before, before, all_keys))


def login(env):
    return settings.postgres(env, "SERVICE_PORT", 5434, dbname=NAME, user=NAME, password=env["OPS_PASSWORD"])


def prepare(admin_login, name, password):
    """데이터베이스와 계정을 만든다. 이미 있으면 비밀번호와 구조만 맞춘다"""
    ident = sql.Identifier(name)
    with psycopg.connect(**admin_login, autocommit=True) as con:
        exists = con.execute("select 1 from pg_roles where rolname = %s", (name,)).fetchone()
        con.execute(sql.SQL("{} role {} login password {}").format(sql.SQL("alter" if exists else "create"), ident, sql.Literal(password)))
        if not con.execute("select 1 from pg_database where datname = %s", (name,)).fetchone():
            con.execute(sql.SQL("create database {} owner {}").format(ident, ident))
        con.execute(sql.SQL("revoke connect on database {} from public").format(ident))
    result = {**admin_login, "dbname": name, "user": name, "password": password}
    with psycopg.connect(**result) as con:
        con.execute((Path(__file__).parent / "ops_schema.sql").read_text(encoding="utf-8"))
    return result


if __name__ == "__main__":
    env = settings.load_env()
    prepare(settings.postgres(env, "SERVICE_PORT", 5434, dbname="postgres", user="postgres", password=env["SERVICE_ADMIN_PASSWORD"]), NAME, env["OPS_PASSWORD"])
    print("운영 DB를 준비했습니다.")
