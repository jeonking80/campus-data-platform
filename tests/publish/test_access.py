"""역할×자원 전체 표 (DB-07, DB-08). 기대값은 설계서 10장의 표를 읽어 정하고, 볼 수 있는 행은 RLS를 거치지 않고 따로 계산한다"""
import json
import re
import uuid
from datetime import date
from pathlib import Path

import psycopg
import pytest
from psycopg.rows import dict_row

from pipeline.publish import DETAIL
from school import DAYS, UNIVS, World, temporary

COLUMNS = {"학생": "STUDENT", "교수": "PROFESSOR", "취업지원": "CAREER_STAFF", "사업단": "PROJECT_STAFF", "대학 관리자": "UNIV_ADMIN", "플랫폼 관리자": "PLATFORM_ADMIN", "데이터 운영자": "DATA_OPERATOR"}
ROLES = list(COLUMNS.values())
# 설계서 표의 줄마다 실제 테이블
RESOURCES = {
    "학생, 개인정보, 취업, 실습, 비교과": ("student", "student_scope", "student_pii", "employment", "internship", "program_participation"),
    "교과목 이수": ("grade_record",), "성적 원점수": ("grade_score",), "LMS 이수": ("lms_enrollment",),
    "지표": ("metric_value", "metric_progress"), "실행 이력": ("pipeline_run",), "취업 등록의 연도별 건수, 격리 사유": ("pipeline_year_count", "quarantine_item"),
    "열람 기록": ("access_log",), "변경 이력": ("change_log",), "사용자 관리": ("user_account",), "대학 등록, SSO 설정": ("sso_config",), "대학 이름": ("university",),
    "학과, 기업": ("department", "company"), "교수 정보": ("professor",), "지도교수 배정": ("advisor_assignment",), "게시 정보 (기준일, 실패한 원천)": ("release", "published_university"), "로그인 세션": ("login_session",),
    "규정과 지표 정의": ("regulation_doc",), "AI 질문 횟수": ("ai_usage",),
}
LOCKED = {"login_session"}         # 앱에 조회 권한이 없는 표. 조회하면 0행이 아니라 오류다
OPEN = {"published_state"}          # 대학과 관계없는 한 줄. 활성 슬롯과 전환 시각만 있다
ISSUER = {None: "https://idp.example/platform", **{u.id: f"https://idp.example/{c}" for c, u in UNIVS.items()}}
UNIV_ROLES = ("STUDENT", "PROFESSOR", "CAREER_STAFF", "PROJECT_STAFF", "UNIV_ADMIN")


def design():
    """{(줄, 역할): 조회 범위}"""
    text = (Path(__file__).resolve().parents[2] / "docs/01_data-design.md").read_text(encoding="utf-8")
    lines = re.search(r"^### 역할별 조회 범위\n\n((?:\|.*\n)+)", text, re.M)[1].splitlines()
    head, _, *rows = [[c.strip() for c in line.strip("|").split("|")] for line in lines]
    assert [COLUMNS[c] for c in head[1:]] == ROLES
    return {(row[0], role): cell for row in rows for role, cell in zip(ROLES, row[1:], strict=True)}


RULES = design()


def allowed(scope, me, row, facts):
    """me가 이 행을 볼 수 있는가"""
    mine = row.get("university_id") == me["university_id"]
    student = facts["student"].get((row.get("university_id"), row.get("student_key")))
    return {
        "없음": lambda: False, "전체": lambda: True, "모든 대학": lambda: True, "소속 대학": lambda: mine,
        "본인": lambda: mine and me["person_key"] == row["student_key" if "student_key" in row else "professor_key"],
        "담당 학생": lambda: mine and (me["university_id"], me["person_key"], row["student_key"]) in facts["advising"],
        "졸업자·수료자·4학년": lambda: mine and (student["status_code"] in ("GRADUATED", "COMPLETED") or (student["status_code"], student["grade_level"]) == ("ENROLLED", 4)),
        "실습 참여 학생": lambda: mine and (me["university_id"], row["student_key"]) in facts["interns"],
        "공통과 소속 대학": lambda: row["university_id"] is None or mine,
        "소속 학과": lambda: mine and row["department_key"] == facts["professor"].get((me["university_id"], me["person_key"])),
        "본인의 현재 배정": lambda: mine and row["professor_key"] == me["person_key"] and row["ended_on"] is None,
        "본인 조회": lambda: row["user_id"] == me["user_id"],
        "대학, SSO 설정, 관리자·운영자 계정": lambda: row["target"] != "user_account" or bool(facts["roles"][row["change_id"]] & {"UNIV_ADMIN", "PLATFORM_ADMIN", "DATA_OPERATOR"}),
        "대학 관리자·데이터 운영자, 본인": lambda: row["user_id"] == me["user_id"] or row["role"] in ("UNIV_ADMIN", "DATA_OPERATOR"),
    }[scope]()


def text(rows):
    return sorted(json.dumps(r, default=str, sort_keys=True) for r in rows)


def roles_at(changes):
    """{이력 번호: 바꾸기 전과 뒤의 역할}. 이름이나 상태만 바꾼 이력에는 역할이 없으므로 앞의 이력에서 이어 온다"""
    now, found = {}, {}
    for c in sorted((c for c in changes if c["target"] == "user_account"), key=lambda c: c["change_id"]):
        before = now.get(c["target_key"])
        now[c["target_key"]] = (c["after"] or {}).get("role", before)
        found[c["change_id"]] = {before, now[c["target_key"]]}
    return found


class Service:
    def __init__(self, world, users):
        self.world, self.users = world, users
        self.active = world.active
        self.tables = {t: self.seen_by_owner(t) for tables in RESOURCES.values() for t in tables}
        self.facts = {
            "roles": roles_at(self.tables["change_log"]),
            "student": {(r["university_id"], r["student_key"]): r for r in self.tables["student"]},
            "advising": {(r["university_id"], r["professor_key"], r["student_key"]) for r in self.tables["advisor_assignment"] if r["ended_on"] is None},
            "interns": {(r["university_id"], r["student_key"]) for r in self.tables["internship"]},
            "professor": {(r["university_id"], r["professor_key"]): r["department_key"] for r in self.tables["professor"]}}

    def seen_by_owner(self, table):
        return self.world.sql(f"select * from svc.{table}" + (f" where slot = '{self.active}'" if table in DETAIL else ""))

    def expected(self, me, resource, table):
        return [r for r in self.tables[table] if allowed(RULES[resource, me["role"]], me, r, self.facts)]

    def login(self, me):
        """me의 문맥으로 연 접속. 끝나면 되돌린다. 문맥은 화면과 같은 네 가지"""
        con = psycopg.connect(**self.world.admin, options="-c role=app_user", row_factory=dict_row)
        for name in ("user_id", "role", "university_id", "person_key"):
            con.execute("select set_config(%s, %s, true)", (f"app.{name}", str(me.get(name) or "")))
        return con


def fill(school):
    """역할의 경계에 있는 학생과 교수를 더한다"""
    old = school.rows["professor"][0]["professor_key"]
    past, other = (school.add("professor", professor_key=str(uuid.uuid5(uuid.NAMESPACE_OID, f"{school.univ}{n}")), department_key=d, is_active=True)["professor_key"] for n, d in (("PAST", "010"), ("OTHER", "050")))
    edge = [school.student(status="ON_LEAVE", grade=4), school.student(status="COMPLETED"), school.student(grade=4), school.student(grade=3), school.graduate()]
    n = len(school.rows["grade"])
    for i, p in enumerate(edge):
        school.add("grade", grade_id=n + i, student_key=p, course_code="C1", year=2025, term="1", raw_score=70, letter_grade="C0", is_passed=True)
        school.course(p)
        school.program(p)
        # 지난 담당은 볼 수 없고, 지금 담당은 휴학생과 졸업자여도 볼 수 있다
        school.add("advisor_assignment", student_key=p, professor_key=past, started_on=date(2024, 3, 1), ended_on=date(2025, 2, 28))
        school.add("advisor_assignment", student_key=p, professor_key=other if i % 2 else old, started_on=date(2025, 3, 1))
    school.intern(edge[0])
    school.bad = {"EMPLOYMENT": [{"origin": "INPUT", "row_no": 900, "source_record_id": "70", "reason_code": "DUPLICATE_EXACT", "is_derived": False, "other_reasons": [], "raw": "{}"}]}
    return {"STUDENT": [edge[0], edge[4], school.rows["student"][0]["student_key"]], "PROFESSOR": [old, past, other]}


@pytest.fixture(scope="module")
def service(tmp_path_factory):
    with temporary() as (admin, name, ops_login):
        world = World(admin, name, ops_login, tmp_path_factory.mktemp("access"))
        world.sql("update svc.published_state set min_gap = '0'")
        people = {code: fill(school) for code, school in world.schools.items()}
        for day in DAYS[:2]:                     # 두 슬롯의 내용이 서로 다르다
            world.save(day)
            assert world.publish(day) == {"GAON": [], "NURI": []}
            world.grow()
        world.sql("insert into svc.sso_config (issuer, university_id, client_id) select * from unnest(%s::text[], %s::int[], %s::text[])", (list(ISSUER.values()), list(ISSUER), ["web"] * 3))
        accounts = [(u.id, role, p) for c, u in UNIVS.items() for role in UNIV_ROLES for p in people[c].get(role, [None])] + [(u.id, "UNIV_ADMIN", None) for u in UNIVS.values()] + [(None, r, None) for r in ("PLATFORM_ADMIN", "DATA_OPERATOR") * 2]     # 관리자는 동료가 있어야 서로의 권한을 볼 수 있다
        users = [world.sql("insert into svc.user_account (university_id, issuer, subject, role, person_key) values (%s, %s, %s, %s, %s) returning *", (u, ISSUER[u], f"user{i}", role, p))[0]
                 for i, (u, role, p) in enumerate(accounts)]
        for u in UNIVS.values():                 # 바꾼 이력. 이름과 상태만 바꾸면 이력에 역할이 적히지 않는다
            for start in ("UNIV_ADMIN", "CAREER_STAFF"):
                (made,) = world.sql("insert into svc.user_account (university_id, issuer, subject, role) values (%s, %s, %s, %s) returning user_id", (u.id, ISSUER[u.id], f"changed {start}", start))
                for change in ("display_name = '새 이름'", "role = 'UNIV_ADMIN'", "display_name = '관리자'", "role = 'CAREER_STAFF'", "is_active = false"):
                    world.sql(f"update svc.user_account set {change} where user_id = %s", (made["user_id"],))
        for me in users:
            if me["university_id"]:
                world.sql("insert into svc.access_log (university_id, user_id, role, student_key, resource) values (%s, %s, %s, gen_random_uuid(), 'student_detail')", (me["university_id"], me["user_id"], me["role"]))
                world.sql("insert into svc.ai_usage (user_id, university_id) values (%s, %s)", (me["user_id"], me["university_id"]))
            world.sql("insert into svc.login_session (token_hash, user_id) values (sha256(%s), %s)", (me["subject"].encode(), me["user_id"]))
        yield Service(world, users)


def relations(con):
    """svc의 모든 표와 뷰. {이름: 종류}. p는 슬롯이 있는 표, 그 아래의 a·b는 child"""
    return {r["relname"]: "child" if r["relispartition"] else r["relkind"]
            for r in con.execute("select relname, relkind::text, relispartition from pg_class where relnamespace = 'svc'::regnamespace and relkind in ('r', 'p', 'v', 'm', 'f')")}


def uncovered(con):
    """설계서의 표에 없는 테이블"""
    return {n for n, kind in relations(con).items() if kind != "child"} - {t for tables in RESOURCES.values() for t in tables} - OPEN


def test_db07_table_is_complete(service):
    """표의 줄과 시험의 줄이 같고, 모든 테이블이 어느 한 줄에 들어 있다"""
    assert {resource for resource, _ in RULES} == set(RESOURCES) and len(RULES) == len(RESOURCES) * 7
    tables = [t for tables in RESOURCES.values() for t in tables]
    assert len(tables) == len(set(tables))
    with service.login({}) as con:
        assert uncovered(con) == set()
        assert set(tables) <= set(relations(con))


@pytest.mark.parametrize("role", ROLES)
def test_db07_read(service, role):
    """이 역할의 모든 계정에 보이는 행이 표와 정확히 같다"""
    users = [u for u in service.users if u["role"] == role]
    found = dict.fromkeys(RESOURCES, 0)
    for me in users:
        with service.login(me) as con:
            for resource, tables in RESOURCES.items():
                for table in tables:
                    want = service.expected(me, resource, table)
                    if table in LOCKED:
                        assert want == [] and attempt(con, f"select 1 from svc.{table}") is None
                        continue
                    assert text(con.execute(f"select * from svc.{table}")) == text(want), (table, me["subject"], RULES[resource, role])
                    found[resource] += len(want)
    # 시험 데이터에 볼 행과 보면 안 되는 행이 모두 있다. 비어 있어서 통과한 칸이 없다
    for resource, count in found.items():
        scope, total = RULES[resource, role], sum(len(service.tables[t]) for t in RESOURCES[resource]) * len(users)
        assert (count == 0) == (scope == "없음") and (count == total) == (scope in ("전체", "모든 대학")), (resource, scope, count, total)


def test_db07_scopes_are_narrow(service):
    """경계에 있는 사람들: 지난 담당만 있는 교수, 휴학생, 반대 슬롯"""
    seen = {}
    for me in service.users:
        with service.login(me) as con:
            seen[me["user_id"]] = {str(r["student_key"]) for r in con.execute("select student_key from svc.student_pii")}
    gaon = [u for u in service.users if u["university_id"] == 1]
    professors = [len(seen[u["user_id"]]) for u in gaon if u["role"] == "PROFESSOR"]
    assert professors == [33, 0, 2]
    leave = str(next(u for u in gaon if u["role"] == "STUDENT")["person_key"])
    assert [leave in seen[u["user_id"]] for u in gaon if u["role"] in ("CAREER_STAFF", "PROJECT_STAFF")] == [False, True]
    other = "b" if service.active == "a" else "a"
    for table in ("student", "internship", "grade_score"):
        assert len(service.world.sql(f"select 1 from svc.{table} where slot = %s", (other,))) not in (0, len(service.tables[table]))


@pytest.mark.parametrize("me", ({}, {"university_id": 1}, {"role": "UNIV_ADMIN"}, {"role": "CAREER_STAFF", "user_id": 1}, {"university_id": 1, "role": "NOBODY"}, {"university_id": 1, "role": "STUDENT"}, {"university_id": 1, "role": "PROFESSOR"}), ids=str)
def test_db07_broken_context(service, me):
    """문맥이 비었거나 일부만 있으면 학생, 지표, 이력, 계정은 0행이다"""
    with service.login(me) as con:
        shown = {t for t in service.tables.keys() - LOCKED if con.execute(f"select 1 from svc.{t} limit 1").fetchone()}
    assert shown <= ({"university", "department", "company", "release", "published_university", "regulation_doc"} if me.get("university_id") else {"user_account"} if me.get("user_id") else set())


# ── 쓰기 ──
def manages(me, university, role):
    """설계서 10장 '계정 관리'의 표"""
    return {"UNIV_ADMIN": me["university_id"] == university and role in UNIV_ROLES, "PLATFORM_ADMIN": role in ("UNIV_ADMIN", "DATA_OPERATOR")}.get(me["role"], False)


def attempt(con, query, params=()):
    """바뀐 행. 권한이나 RLS가 막으면 None"""
    try:
        with con.transaction(force_rollback=True):
            return con.execute(query, params).fetchall()
    except psycopg.errors.InsufficientPrivilege:
        return None


@pytest.mark.parametrize("role", ROLES)
def test_db07_write(service, role):
    """앱이 쓸 수 있는 것은 대학, SSO 설정, 계정, 열람 기록, AI 질문 횟수뿐이고 역할마다 정해져 있다"""
    platform = role == "PLATFORM_ADMIN"
    editable = {"university": ("name", lambda me, r: platform), "sso_config": ("client_id", lambda me, r: platform),
                "user_account": ("is_active", lambda me, r: manages(me, r["university_id"], r["role"]) and r["user_id"] != me["user_id"])}
    for me in (u for u in service.users if u["role"] == role):
        with service.login(me) as con:
            for name, kind in relations(con).items():
                plain = con.execute("select attname from pg_attribute where attrelid = %s::regclass and attnum > 0 and attidentity = '' and attgenerated = '' order by attnum limit 1", (f"svc.{name}",)).fetchone()["attname"]
                column = editable.get(name, (plain,))[0]
                if kind == "v":                    # 고칠 수 없는 뷰
                    assert not con.execute("select has_table_privilege(%s, 'insert, update, delete, truncate') as ok", (f"svc.{name}",)).fetchone()["ok"]
                    continue
                assert attempt(con, f"delete from svc.{name} returning 1") is None and attempt(con, f"truncate svc.{name}") is None, name
                changed = attempt(con, f"update svc.{name} set {column} = {column} returning *")
                if name in editable:
                    assert text(changed) == text(r for r in service.tables[name] if editable[name][1](me, r)), name
                else:
                    assert changed is None, name
                if name not in (*editable, "access_log", "ai_usage"):      # 자기 이름으로만 더하는 것은 구조 시험에서 본다
                    assert attempt(con, f"insert into svc.{name} default values returning 1") is None, name
                if kind == "child":
                    assert attempt(con, f"select 1 from svc.{name}") is None, name
            assert bool(attempt(con, "insert into svc.university values (9, 'NEW', '새 대학교', 'KR-11') returning 1")) == platform
            assert bool(attempt(con, "insert into svc.sso_config (issuer, university_id, client_id) values ('https://idp.example/new', 1, 'web') returning 1")) == platform
            for university, roles in ((1, UNIV_ROLES), (2, UNIV_ROLES), (None, ("PLATFORM_ADMIN", "DATA_OPERATOR"))):
                for new in roles:
                    person = uuid.uuid4() if new in ("STUDENT", "PROFESSOR") else None
                    made = attempt(con, "insert into svc.user_account (university_id, issuer, subject, role, person_key) values (%s, %s, 'new', %s, %s) returning 1", (university, ISSUER[university], new, person))
                    assert bool(made) == manages(me, university, new), (me["subject"], university, new)
            # 고칠 수 있는 계정이라도 만들 수 없는 역할이나 대학으로는 바꾸지 못한다
            for user in (u for u in service.users if editable["user_account"][1](me, u)):
                for university, roles in ((1, UNIV_ROLES), (2, UNIV_ROLES), (None, ("PLATFORM_ADMIN", "DATA_OPERATOR"))):
                    for new in roles:
                        person = uuid.uuid4() if new in ("STUDENT", "PROFESSOR") else None
                        made = attempt(con, "update svc.user_account set university_id = %s, issuer = %s, role = %s, person_key = %s where user_id = %s returning 1", (university, ISSUER[university], new, person, user["user_id"]))
                        assert bool(made) == manages(me, university, new), (me["subject"], user["subject"], university, new)
            # 조건 없이 한꺼번에 바꾸면 조회 정책을 거치지 않으므로 수정 정책만으로 막아야 한다
            for university, new in ((1, "UNIV_ADMIN"), (2, "UNIV_ADMIN"), (None, "PLATFORM_ADMIN"), (None, "DATA_OPERATOR")):
                if not manages(me, university, new):
                    try:
                        with con.transaction(force_rollback=True):
                            assert con.execute("update svc.user_account set university_id = %s, issuer = %s, role = %s, person_key = null", (university, ISSUER[university], new)).rowcount == 0, (me["subject"], university, new)
                    except psycopg.errors.InsufficientPrivilege:
                        pass
            # 열람 기록은 대학 소속 사용자가 자기 이름으로만 남긴다
            log = "insert into svc.access_log (university_id, user_id, role, student_key, resource) values (%s, %s, %s, gen_random_uuid(), 'x')"
            own = (me["university_id"] or 1, me["user_id"], role)
            for values in (own, (3 - own[0], *own[1:]), (own[0], own[1] % len(service.users) + 1, role), (*own[:2], "PROFESSOR" if role == "STUDENT" else "STUDENT")):
                try:
                    with con.transaction(force_rollback=True):
                        con.execute(log, values)
                    made = True
                except psycopg.errors.InsufficientPrivilege:
                    made = False
                assert made == (values == own and me["university_id"] is not None), values


def test_db08_new_table(service):
    """새 테이블을 만들고 설계서의 표에 적지 않으면, 정책이 있더라도 찾아낸다"""
    with psycopg.connect(**service.world.admin, row_factory=dict_row) as con:
        con.execute("create table svc.memo (university_id int, body text)")
        con.execute("alter table svc.memo enable row level security, force row level security")
        con.execute("create policy app_read on svc.memo for select to app_user using (true)")
        con.execute("create view svc.memo_view as select * from svc.memo")
        assert uncovered(con) == {"memo", "memo_view"}
        con.rollback()
