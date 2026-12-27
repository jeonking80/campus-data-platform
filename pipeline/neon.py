"""로컬에서 게시하고 확인한 결과를 공개 데모의 Neon에 올린다 (데이터 설계서 11장).
Neon의 HTTPS용 SQL 주소(/sql)만 쓴다. PostgreSQL의 접속 포트가 막힌 곳에서도 실행된다. 요청 하나가 트랜잭션 하나다."""
import http.client
import json
import re
import urllib.error
import urllib.request
from itertools import count
from urllib.parse import urlsplit

import psycopg

from . import service_db
from .publish import DETAIL, LOCK

# 집계와 운영 이력. 학생 상세(DETAIL)는 슬롯에 따로 넣는다
TABLES = ("release", "published_university", "metric_value", "pipeline_run", "pipeline_year_count", "quarantine_item")
ALONE = f"select pg_advisory_xact_lock({LOCK[0]}, {LOCK[1]})"        # 준비와 올리기는 한 번에 하나만 한다
# 표의 내용을 숫자 하나로 줄인 것. 두 DB의 시간대를 같게 해야 한다
DIGEST = "(select count(*) || ':' || coalesce(sum(('x' || left(md5(to_jsonb(t)::text), 15))::bit(60)::bigint), 0) from svc.{} t)"
# 슬롯이 있는 표의 한 슬롯. 두 DB의 활성 슬롯은 서로 다를 수 있어 슬롯의 이름은 빼고 비교한다
SLOT_DIGEST = "(select count(*) || ':' || coalesce(sum(('x' || left(md5((to_jsonb(t) - 'slot')::text), 15))::bit(60)::bigint), 0) from svc.{} t where slot = '{}')"


class NeonError(RuntimeError):
    """Neon이 거부했거나 답을 받지 못함. 문구에 접속 주소를 넣지 않는다"""


class UploadRefused(ValueError):
    """올리지 않음. Neon의 내용은 바뀌지 않는다"""


class Neon:
    def __init__(self, url):
        """url: 소유자의 접속 주소. postgresql://사용자:비밀번호@호스트/데이터베이스"""
        found = urlsplit(url)
        if found.scheme not in ("postgresql", "postgres") or not found.hostname:
            raise UploadRefused("NEON_DATABASE_URL이 postgresql://사용자:비밀번호@호스트/데이터베이스 모양이 아닙니다")
        self.url, self.endpoint = url, f"https://{found.hostname}/sql"

    def run(self, *statements, timeout=300):
        """한 트랜잭션에서 차례로 실행한다. 하나라도 실패하면 모두 되돌린다. 문장: SQL이나 (SQL, 값들). 값의 자리는 %s. 결과: 문장마다 [{열: 글자}]"""
        queries = [_numbered(*(s if isinstance(s, tuple) else (s, ()))) for s in statements]
        request = urllib.request.Request(self.endpoint, json.dumps({"queries": queries}, ensure_ascii=False).encode(), {
            "Content-Type": "application/json", "Neon-Connection-String": self.url, "Neon-Raw-Text-Output": "true", "Neon-Array-Mode": "true"})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                results = json.load(response)["results"]
        except urllib.error.HTTPError as e:
            raise NeonError(_reason(e)) from None
        except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError) as e:      # 접속이 끊김, 도중에 잘림, JSON이 아님
            raise NeonError(f"응답을 받지 못했습니다 ({type(e).__name__})") from None
        return [[dict(zip([f["name"] for f in r["fields"]], row)) for row in r["rows"]] for r in results]


def _numbered(query, params):
    numbers = count(1)
    return {"query": re.sub("%s", lambda _: f"${next(numbers)}", query) if params else query, "params": [None if p is None else str(p) for p in params]}


def _reason(e):
    try:
        found = json.loads(e.read())
        return f"{found.get('code') or e.code} {found.get('message') or found['msg']}"      # msg는 DB 앞의 Neon 서버가 거부한 것
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError, AttributeError):
        return f"HTTP {e.code}"


# ── 준비 ───────────────────────────────────────────────────
def prepare(neon, password, univs, reset=False, demo=False):
    """역할, 구조, 대학. 로컬의 service_db.prepare와 같은 파일을 쓴다. 여러 번 실행해도 된다. password: app_user의 비밀번호. 없으면 바꾸지 않는다"""
    (state,), = neon.run("""select (select rolbypassrls from pg_roles where rolname = current_user) as bypass,
                              (select obj_description(oid, 'pg_namespace') from pg_namespace where nspname = 'svc') as digest,
                              exists (select 1 from pg_namespace where nspname = 'svc') as made,
                              (select count(*) from pg_class where relkind in ('r', 'p') and relnamespace::regnamespace::text !~ '^(pg_|information_schema$|svc$|neon)') as others""")
    if state["others"] != "0":
        raise UploadRefused("다른 표가 있는 데이터베이스입니다. 이 프로젝트만 쓰는 새 Neon 프로젝트의 주소를 넣으세요")
    if state["bypass"] != "t":
        raise UploadRefused("소유자 역할의 주소가 아닙니다. Neon 프로젝트를 만들 때 생긴 역할의 주소를 넣으세요")
    schema, digest = service_db.structure()
    if state["made"] == "t" and not reset and state["digest"] != digest:
        raise service_db.SchemaChanged("Neon의 구조가 schema.sql과 다릅니다. 올린 데이터를 지우고 새로 만들려면 --reset을 붙이세요")
    work = [ALONE, (service_db.FOLDER / "roles.sql").read_text(encoding="utf-8"),
            # 소유자도 데이터를 올릴 때는 publisher의 권한만 쓴다. app_user는 권한을 시험할 때 쓴다
            "grant publisher, app_user to current_user with inherit false, set true",
            """do $do$ begin
                 execute format('revoke connect on database %I from public', current_database());
                 execute format('grant connect on database %I to publisher, app_user', current_database());
               end $do$"""]
    if password:
        work += [("select set_config('campus.password', %s, true) is null", (password,)),
                 "do $do$ begin execute format('alter role app_user password %L', current_setting('campus.password')); end $do$"]
    if state["made"] == "t" and reset:
        work.append("drop schema svc cascade")
    if state["made"] != "t" or reset:
        # 요청에는 문장을 하나씩만 담을 수 있어 여러 문장인 파일은 DO 안에서 실행한다
        work += [f"do $do$ begin execute $file${schema}$file$; execute 'comment on schema svc is ''{digest}'''; end $do$"]
    work += service_db.universities(univs) + service_db.regulations(univs)
    if demo:
        work += service_db.accounts(univs)
    neon.run(*work)


# ── 올리기 ─────────────────────────────────────────────────
def upload(local, neon, univs):
    """로컬의 서비스 DB와 똑같게 만든다. 학생 상세는 바뀌었을 때만 쉬는 슬롯에 넣고 전환한다. 몇 번을 다시 실행해도 결과가 같다. local: 로컬 publisher의 접속 정보. 결과: {대학: (보이는 기준일, 새로 올린 게시 수)}"""
    # 무엇을 보낼지 줄이는 데만 쓴다. 보내는 사이에 바뀔 수 있으므로 올려도 되는지는 잠금을 얻은 뒤에 확인한다
    (active, switched), found = _remote(neon, univs)
    remote, target = dict(zip([u.id for u in univs], found)), "b" if active == "a" else "a"
    results = {}
    with psycopg.connect(**local) as con:
        # 모든 표를 같은 시점의 것으로 읽는다. 도중에 로컬에서 다시 게시해도 섞이지 않는다
        con.execute("set transaction isolation level repeatable read read only")
        con.execute("set local time zone 'UTC'")
        everyone = [_Local(con, univ) for univ in univs]
        detail = any(here.students for here in everyone) and any(here.details() != remote[here.id]["details"] for here in everyone)
        # 잠금을 얻은 뒤, 처음에 본 Neon이 그대로이고 더 새로운 결과가 없는지 확인한다
        guard = ["set local time zone 'UTC'", ALONE, "set local role publisher", *[q for here in everyone for q in (here.context, here.not_older())], _still(active, switched)]
        work = [*guard]
        if detail:
            # 비우는 동안에는 화면의 조회가 기다리므로 넣기 전에 따로 끝낸다. 그 뒤에 실패해도 화면은 옛 슬롯을 본다
            _send(neon, univs, *guard, "select svc.reset_inactive_slot()")
        for univ, here in zip(univs, everyone):
            there = remote[univ.id]
            con.execute(*here.context)
            work += [here.context, *here.changes(there), *here.checks()]
            if detail:
                work += [*here.fill(target), *here.same_details(target)]
            results[univ.code] = here.shown, len(here.releases - there["releases"])
    if detail:
        work += ["select svc.analyze_inactive_slot()", ("select svc.switch_active_slot(%s)", (target,))]
    # 체험 계정의 교수와 학생을 올린 데이터의 사람과 잇는다. 계정은 소유자만 만들 수 있다
    work += ["select svc.purge_logs()", "reset role", *service_db.demo_people(univs)]
    _send(neon, univs, *work)
    return results


def _send(neon, univs, *work):
    """올리지 않은 이유를 알기 쉽게 바꾼다"""
    try:
        neon.run(*work)
    except NeonError as e:
        if "MOVED" in str(e):
            raise UploadRefused("올리는 사이에 다른 곳에서 먼저 올렸습니다. 다시 실행하세요") from None
        if older := re.search(r"NEWER:(\d+):([\d-]+)", str(e)):
            name = next(u.name for u in univs if u.id == int(older[1]))
            raise UploadRefused(f"{name}: Neon에 더 새로운 결과가 있어 올리지 않았습니다 ({older[2]} 기준)") from None
        if str(e).startswith("55P03"):
            raise UploadRefused("화면의 조회가 끝나지 않아 슬롯을 비우지 못했습니다. 잠시 뒤 다시 실행하세요") from None
        if gap := re.match(r"P0001 (전환 후 .*)", str(e)):
            raise UploadRefused(f"{gap[1]}. 잠시 뒤 다시 실행하세요") from None
        raise


def _still(active, switched):
    """그 사이에 다른 곳에서 슬롯을 바꿨으면 글자를 숫자로 바꾸다 오류가 나서 모두 되돌아간다. 두 번 바꿔 같은 슬롯으로 돌아온 것도 찾는다"""
    return "select case when active_slot = %s and switched_at = %s::timestamptz then 0 else ('MOVED:' || active_slot)::int end from svc.published_state", (active, switched)


def _remote(neon, univs):
    """((활성 슬롯, 전환한 시각), 대학마다 {이미 있는 게시, 실행, 격리 목록까지 올린 실행의 번호, 학생 상세의 지문})"""
    _, digest = service_db.structure()
    (found,), = neon.run("select (select obj_description(oid, 'pg_namespace') from pg_namespace where nspname = 'svc') as digest")
    if found["digest"] != digest:
        raise UploadRefused("Neon의 구조가 schema.sql과 다릅니다. 먼저 python -m pipeline.service_db --neon을 실행하세요")
    rows = neon.run(*[("""select (select jsonb_agg(release_id) from svc.release where university_id = %s) as releases, jsonb_agg(run_id) as runs,
                            jsonb_agg(run_id) filter (where quarantine_listed) as listed from svc.pipeline_run where university_id = %s""", (u.id, u.id)) for u in univs])
    _, (state,) = neon.run("set local time zone 'UTC'", "select active_slot, switched_at from svc.published_state")
    queries = [q for u in univs for q in (("select set_config('app.university_id', %s, true)", (str(u.id),)), _details(state["active_slot"]))]
    details = neon.run("set local time zone 'UTC'", "set local role publisher", *queries)[3::2]
    return (state["active_slot"], state["switched_at"]), [{**{k: set(json.loads(v or "[]")) for k, v in r.items()}, "details": list(d.values())} for (r,), (d,) in zip(rows, details)]


def _details(slot):
    return "select " + ", ".join(f"{SLOT_DIGEST.format(t, slot)} as {t}" for t in DETAIL)


class _Local:
    """로컬 서비스 DB에 있는 대학 하나의 내용"""
    def __init__(self, con, univ):
        self.con, self.context = con, ("select set_config('app.university_id', %s, true)", (str(univ.id),))
        con.execute(*self.context)
        self.releases = {r for r, in con.execute("select release_id from svc.release")}
        found = con.execute("select last_attempt_as_of::text, last_attempt_at::text, as_of_date::text from svc.published_university left join svc.release using (release_id)").fetchone()
        if not found:
            raise UploadRefused(f"{univ.name}: 로컬에서 게시한 적이 없습니다. 먼저 python -m pipeline publish를 실행하세요")
        self.id, (*self.attempt, self.shown) = univ.id, found
        self.runs = {r for r, in con.execute("select run_id from svc.pipeline_run")}
        self.slot, = con.execute("select active_slot from svc.published_state").fetchone()
        self.students, = con.execute("select count(*) from svc.student where slot = %s", (self.slot,)).fetchone()

    def not_older(self):
        """Neon의 마지막 게시 시도가 로컬보다 나중이면 글자를 숫자로 바꾸다 오류가 나서 모두 되돌아간다. 이 실행이 로컬을 읽은 뒤에 다른 실행이 올렸을 수 있다"""
        return ("""select max(case when (last_attempt_as_of, last_attempt_at) > (%s::date, %s::timestamptz) then ('NEWER:' || university_id || ':' || last_attempt_as_of)::int end)
                   from svc.published_university""", self.attempt)

    def rows(self, table, where="true", params=()):
        return self.con.execute(f"select coalesce(jsonb_agg(to_jsonb(t)), '[]')::text from svc.{table} t where {where}", params).fetchone()[0]

    def changes(self, there):
        """게시, 연도별 건수, 격리 목록은 내용이 바뀌지 않으므로 Neon에 없는 것만 보낸다. 실행은 상태가 바뀔 수 있어 모두 보낸다"""
        new = "release_id = any (%s)", [sorted(self.releases - there["releases"])]
        return [self.insert("release", "on conflict (release_id) do nothing", *new), self.insert("metric_value", "on conflict do nothing", *new),
                self.insert("published_university", """on conflict (university_id) do update set release_id = excluded.release_id, last_attempt_as_of = excluded.last_attempt_as_of,
                              last_attempt_status = excluded.last_attempt_status, last_attempt_at = excluded.last_attempt_at, last_failed_sources = excluded.last_failed_sources"""),
                ("delete from svc.release where not release_id = any (%s)", (_array(self.releases),)),
                self.insert("pipeline_run", "on conflict (run_id) do update set status = excluded.status, quarantine_listed = excluded.quarantine_listed"),
                ("delete from svc.pipeline_run where not run_id = any (%s)", (_array(self.runs),)),
                self.insert("pipeline_year_count", "on conflict do nothing", "run_id = any (%s)", [sorted(self.runs - there["runs"])]),
                self.insert("quarantine_item", "on conflict do nothing", "run_id = any (%s)", [sorted(self.runs - there["listed"])])]

    def insert(self, table, conflict, *where):
        return f"insert into svc.{table} select * from jsonb_populate_recordset(null::svc.{table}, %s::jsonb) {conflict}", (self.rows(table, *where),)

    def details(self):
        self.con.execute(*self.context)
        return list(self.con.execute(_details(self.slot)).fetchone())

    def fill(self, target):
        """학생 상세를 쉬는 슬롯에 넣는다. 열 이름을 행마다 보내지 않도록 값만 배열로 보낸다"""
        self.con.execute(*self.context)
        for table in DETAIL:
            columns = self.con.execute("select attname, format_type(atttypid, atttypmod) from pg_attribute where attrelid = %s::regclass and attnum > 0 and not attisdropped and attname <> 'slot' order by attnum", (f"svc.{table}",)).fetchall()
            names, values = ", ".join(c for c, _ in columns), ", ".join(f"(r->>{i})::{kind}" for i, (_, kind) in enumerate(columns))
            rows, = self.con.execute(f"select coalesce(json_agg(json_build_array({names})), '[]')::text from svc.{table} where slot = %s", (self.slot,)).fetchone()
            yield f"insert into svc.{table} (slot, {names}) select %s, {values} from json_array_elements(%s::json) r", (target, rows)

    def same_details(self, target):
        for table, want in zip(DETAIL, self.details()):
            yield f"select case when d = %s then 0 else ('{table}: 로컬과 다름 ' || d)::int end from (select {SLOT_DIGEST.format(table, target)} as d) x", (want,)

    def checks(self):
        """올린 뒤의 내용이 로컬과 다르면 글자를 숫자로 바꾸다 오류가 나서 모두 되돌아간다"""
        for table in TABLES:
            digest = DIGEST.format(table)
            want = self.con.execute(f"select {digest}").fetchone()[0]
            yield f"select case when d = %s then 0 else ('{table}: 로컬과 다름 ' || d)::int end from (select {digest} as d) x", (want,)


def _array(names):
    """게시와 실행의 번호에는 따옴표나 쉼표가 없다"""
    return "{" + ",".join(sorted(names)) + "}"
