"""운영 DB: 실행 기록과 잠금. 저장소의 버킷도 함께 준비: uv run python -m pipeline.ops"""
import secrets
from contextlib import contextmanager, suppress
from datetime import timedelta
from pathlib import Path

import boto3
import psycopg
from botocore.config import Config
from psycopg import sql
from psycopg.rows import dict_row

from . import settings
from .gate import COUNTS, YEAR_COUNTS
from .sources import SOURCES

NAME = "pipeline_ops"
BUCKETS = ("lake-raw", "lake-quarantine", "lake-refined", "lake-pii")
LOCK_CLASS = 20261       # 다른 용도의 권고 잠금과 겹치지 않게 하는 번호


def _university(university_id):
    return university_id * 100 + 99     # 원천의 번호는 00부터 매긴다


class AlreadyFinished(RuntimeError):
    """이미 끝난 실행이라 고칠 수 없음"""


class LockLost(RuntimeError):
    """잠금을 쥔 접속이 끊어짐"""


class Ops:
    def __init__(self, login):
        self.login = login

    def _connect(self):
        return psycopg.connect(**self.login, autocommit=True, row_factory=dict_row)

    def _one(self, query, params):
        with self._connect() as con:
            return con.execute(query, params).fetchone()

    @contextmanager
    def _hold(self, *locks):
        """권고 잠금 (번호, 함께 쥘 수 있는지)을 차례로 얻어, 쥔 접속을 준다. 하나라도 얻지 못하면 None.
        접속이 끊기면 DB가 잠금을 풀기 때문에, 프로그램이 죽어도 잠긴 채 남지 않는다"""
        with self._connect() as con:
            held = []
            try:
                for number, shared in locks:
                    kind = "_shared" if shared else ""
                    if not con.execute(f"select pg_try_advisory_lock{kind}(%s, %s) ok", (LOCK_CLASS, number)).fetchone()["ok"]:
                        break
                    held.append((number, kind))
                yield con if len(held) == len(locks) else None
            finally:
                # 서버가 끊긴 접속을 정리하는 시점은 정해져 있지 않으므로, 바로 다시 잠글 수 있게 직접 푼다.
                # 그사이 접속이 끊겼다면 DB가 이미 풀었다. 이때의 오류가 실행 결과나 원래 오류를 덮으면 안 된다
                with suppress(psycopg.Error):
                    for number, kind in held:
                        con.execute(f"select pg_advisory_unlock{kind}(%s, %s)", (LOCK_CLASS, number))

    def daily(self):
        """모든 대학의 하루치 처리(daily)의 잠금. 손으로 실행한 것과 예약 실행이 겹치지 않게 한다. 대학의 번호는 1부터라 0은 비어 있다"""
        return self._hold((0, False))

    def university(self, university_id, alone=False):
        """대학 단위의 잠금. 수집은 함께 쥐고 재처리는 혼자 쥔다. 재처리하는 동안 새 상태가 옛 상태 위에 쌓이는 것을 막는다"""
        return self._hold((_university(university_id), not alone))

    @contextmanager
    def lock(self, university_id, source, collecting=False):
        """대학과 원천 단위의 잠금. 기준일이 달라도 하나만 실행한다. 실행 중인 것이 없으면 잠금을 쥔 접속을, 있으면 None을 준다.
        collecting이면 대학의 잠금도 같은 접속으로 함께 쥔다. 재처리 중이면 얻지 못한다"""
        locks = [(_university(university_id), True)] if collecting else []
        with self._hold(*locks, (university_id * 100 + list(SOURCES).index(source), False)) as con:
            if con:
                # 잠금을 얻었는데 실행 중인 기록이 있으면 도중에 죽은 실행이다
                con.execute("""update pipeline_run set status = 'FAILED', failure = 'INTERRUPTED', finished_at = now()
                               where university_id = %s and source = %s and status = 'RUNNING'""", (university_id, source))
            yield con

    def start(self, lock, university_id, source, as_of, now, previous, **values):
        """잠금을 쥔 접속으로 기록한다. 준비하는 사이에 잠금을 잃었으면 시작하지 않는다"""
        run_id = f"{now:%Y%m%dT%H%M%S}-{secrets.token_hex(4)}"
        row = {"run_id": run_id, "university_id": university_id, "source": source, "as_of": as_of, "started_at": now,
               "previous_run_id": previous and previous["run_id"], **values}
        query = sql.SQL("insert into pipeline_run ({}) values ({})").format(sql.SQL(", ").join(map(sql.Identifier, row)), sql.SQL(", ").join(map(sql.Placeholder, row)))
        try:
            lock.execute(query, row)
        except psycopg.OperationalError as e:
            raise LockLost("잠금을 쥔 접속이 끊어짐") from e
        return run_id

    def update(self, run_id, **values):
        with self._connect() as con:
            self._update(con, run_id, values)

    @staticmethod
    def _update(con, run_id, values):
        names = sql.SQL(", ").join(sql.SQL("{} = {}").format(sql.Identifier(k), sql.Placeholder(k)) for k in values)
        query = sql.SQL("update pipeline_run set {} where run_id = {} and status = 'RUNNING' returning run_id").format(names, sql.Placeholder("_id"))
        if con.execute(query, {**values, "_id": run_id}).fetchone() is None:
            raise AlreadyFinished("이미 끝난 실행은 고칠 수 없습니다")

    def get(self, run_id):
        return self._one("select * from pipeline_run where run_id = %s", (run_id,))

    def save_result(self, run_id, tables, **values):
        """검증 결과와 표마다 센 건수를 함께 남긴다. 그사이 중단된 실행이면 아무것도 남기지 않는다"""
        def insert(table, names):
            return sql.SQL("insert into {} ({}) values ({})").format(
                sql.Identifier(table), sql.SQL(", ").join(map(sql.Identifier, names)), sql.SQL(", ").join(sql.Placeholder() * len(names)))
        names, by_year = ("run_id", "table_name", *COUNTS, "quarantine_digest"), ("run_id", "survey_year", *YEAR_COUNTS)
        with self._connect() as con, con.transaction(), con.cursor() as cur:
            self._update(con, run_id, values)
            cur.executemany(insert("pipeline_table_count", names), [(run_id, table, *(c[n] for n in names[2:])) for table, c in tables.items()])
            cur.executemany(insert("pipeline_year_count", by_year), [(run_id, *(y[n] for n in by_year[1:])) for c in tables.values() for y in c.get("years", ())])

    def counts(self, run_id):
        with self._connect() as con:
            return {r["table_name"]: r for r in con.execute("select * from pipeline_table_count where run_id = %s", (run_id,))}

    def approve(self, run_id, by, reason, now):
        """기준을 넘어 중단된 실행을 운영자가 승인한다. 대조가 맞지 않은 실행은 FAILED이므로 승인할 수 없다"""
        if not (by or "").strip() or not (reason or "").strip():
            raise ValueError("승인하는 사람과 사유를 적어야 합니다")
        run = self.get(run_id)
        if run is None or run["status"] != "BLOCKED":
            raise ValueError("중단된 실행만 승인할 수 있습니다")
        with self.lock(run["university_id"], run["source"]) as lock:
            if not lock:
                raise ValueError("이 원천을 수집하고 있어 승인할 수 없습니다")
            if self.get(run_id)["status"] != "BLOCKED":     # 잠그는 사이에 다른 사람이 승인함
                raise ValueError("중단된 실행만 승인할 수 있습니다")
            # 다시 수집했거나 다음 기준일로 넘어갔다면 옛 결과를 되살리지 않는다
            if lock.execute("""update pipeline_run r set status = 'ACCEPTED', approved_by = %s, approved_reason = %s, approved_at = %s
                            where run_id = %s and status = 'BLOCKED' and not exists (
                              select 1 from pipeline_run n where n.university_id = r.university_id and n.source = r.source and n.seq > r.seq)
                            returning run_id""", (by.strip(), reason.strip(), now, run_id)).fetchone() is None:
                raise ValueError("더 나중에 실행한 결과가 있어 승인할 수 없습니다")

    def last(self, university_id, source, as_of):
        """그 기준일의 마지막 실행"""
        return self._one("""select * from pipeline_run where university_id = %s and source = %s and as_of = %s
                            order by seq desc limit 1""", (university_id, source, as_of))

    def collected(self, university_id, source, as_of):
        """그 기준일에 원본을 모두 저장한 마지막 실행. 검증에서 중단되거나 실패했어도 원본은 다시 쓸 수 있다"""
        return self._one("""select * from pipeline_run where university_id = %s and source = %s and as_of = %s and collected_at is not null
                            order by seq desc limit 1""", (university_id, source, as_of))

    def accepted_on(self, university_id, source, as_of):
        """그 기준일의 마지막 승인된 실행"""
        run = self.accepted(university_id, source, before=as_of + timedelta(days=1))
        return run if run and run["as_of"] == as_of else None

    def day_after(self, university_id, day=None):
        """원본이 있는 다음 기준일. day가 없으면 첫 기준일"""
        return self._one("""select min(as_of) as_of from pipeline_run where university_id = %s and collected_at is not null
                            and (%s::date is null or as_of > %s)""", (university_id, day, day))["as_of"]

    def current(self, university_id):
        """기준일과 원천마다 지금 유효한 실행. 날짜순"""
        with self._connect() as con:
            return con.execute("""select distinct on (as_of, source) as_of, source, seq, run_id, previous_run_id, raw_run_id from pipeline_run
                                  where university_id = %s and status = 'ACCEPTED' order by as_of, source, seq desc""", (university_id,)).fetchall()

    def history(self, university_id, after, until):
        """after 뒤부터 until까지 끝난 실행과 표를 합친 건수. 실행한 순서. 검증까지 가지 못한 실행의 건수는 비어 있다.
        years는 취업 등록의 조사연도별 건수. 이 기록이 생기기 전의 실행에는 없다"""
        with self._connect() as con:
            return con.execute("""select r.run_id, r.source, r.as_of, r.status, r.failure, r.started_at, r.finished_at, sum(c.read)::int read_count, sum(c.loaded)::int loaded_count,
                                    sum(c.cause + c.derived)::int quarantined_count, sum(c.reread)::int reread_count,
                                    (select coalesce(jsonb_agg(y), '[]') from pipeline_year_count y where y.run_id = r.run_id) years
                                  from pipeline_run r left join pipeline_table_count c using (run_id)
                                  where university_id = %s and as_of > %s and as_of <= %s and status <> 'RUNNING' group by r.run_id order by r.seq""",
                               (university_id, after, until)).fetchall()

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


def create_buckets(env):
    """없는 버킷만 만든다. 수집과 정제의 키로는 만들 수 없어 관리자 키를 쓴다"""
    client = boto3.client("s3", endpoint_url=f"http://127.0.0.1:{env.get('S3_PORT', '8333')}", region_name="us-east-1", aws_access_key_id=env["S3_ADMIN_ACCESS_KEY"],
                          aws_secret_access_key=env["S3_ADMIN_SECRET_KEY"], config=Config(s3={"addressing_style": "path"}))
    for name in set(BUCKETS) - {b["Name"] for b in client.list_buckets()["Buckets"]}:
        client.create_bucket(Bucket=name)


if __name__ == "__main__":
    env = settings.load_env()
    prepare(settings.postgres(env, "SERVICE_PORT", 5434, dbname="postgres", user="postgres", password=env["SERVICE_ADMIN_PASSWORD"]), NAME, env["OPS_PASSWORD"])
    create_buckets(env)
    print("운영 DB와 저장소의 버킷을 준비했습니다.")
