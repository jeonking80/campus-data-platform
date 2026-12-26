"""로컬의 대학별 로그인 서버(Keycloak)와 여기로 로그인할 가상 사용자. 준비: uv run python -m pipeline.sso
realm 설정(.local/keycloak)을 만들고 같은 사용자를 서비스 DB에 등록한다. 여러 번 실행해도 된다.
학생과 교수는 게시한 데이터에서 한 명씩 고르므로, 서비스 DB를 새로 만들었으면 게시한 뒤에 다시 실행한다"""
import json
import uuid

import psycopg

from . import service_db, settings

CLIENT = "campus-web"
# 로그인 이름: 역할. 역할은 서비스 DB에만 있고 로그인 서버에는 넣지 않는다
STAFF = {"admin": "UNIV_ADMIN", "career": "CAREER_STAFF", "project": "PROJECT_STAFF"}
PEOPLE = {"professor": "PROFESSOR", "student": "STUDENT"}
PLATFORM = {"platform": "PLATFORM_ADMIN", "operator": "DATA_OPERATOR"}
STRANGER = "newcomer"           # 로그인 서버에는 있지만 이 서비스에는 등록하지 않은 사람


def realms(univs, port):
    """[(realm, 발급자, 대학 번호, {로그인 이름: 역할})]"""
    return [(name, f"http://localhost:{port}/realms/{name}", univ, roles) for name, univ, roles in [(u.code.lower(), u.id, STAFF) for u in univs] + [("platform", None, PLATFORM)]]


def subject(realm, user):
    """토큰의 sub. 로그인 서버를 새로 만들어도 등록해 둔 계정과 맞도록 정해 둔다"""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"campus:{realm}/{user}"))


def settings_of(realm, users, password, app):
    """Keycloak이 처음 시작할 때 읽는 realm 하나"""
    return {
        "realm": realm, "enabled": True, "bruteForceProtected": True, "registrationAllowed": False, "resetPasswordAllowed": False,
        "internationalizationEnabled": True, "supportedLocales": ["ko"], "defaultLocale": "ko",
        # 비밀값이 없는 클라이언트다. 코드를 가로채도 쓸 수 없도록 PKCE를 요구하고, 돌아올 주소를 하나로 정한다
        "clients": [{"clientId": CLIENT, "publicClient": True, "standardFlowEnabled": True, "implicitFlowEnabled": False, "directAccessGrantsEnabled": False,
                     "redirectUris": [f"{app}/login/callback"], "webOrigins": [], "attributes": {"pkce.code.challenge.method": "S256", "post.logout.redirect.uris": f"{app}/login"}}],
        "users": [{"id": subject(realm, u), "username": u, "enabled": True, "emailVerified": True, "email": f"{u}@{realm}.example.invalid", "firstName": u, "lastName": "가상",
                   "credentials": [{"type": "password", "value": password, "temporary": False}]} for u in users]}


def accounts(found):
    """[(SQL, 값들)]"""
    return [("insert into svc.sso_config (issuer, university_id, client_id) values (%s, %s, %s) on conflict (issuer) do nothing", (issuer, univ, CLIENT)) for _, issuer, univ, _ in found] + [
        ("insert into svc.user_account (university_id, issuer, subject, role, display_name) values (%s, %s, %s, %s, %s) on conflict (issuer, subject) do nothing", (univ, issuer, subject(realm, user), role, user))
        for realm, issuer, univ, roles in found for user, role in roles.items()]


# 담당 학생이 가장 많은 교수와, 그 교수의 학생 가운데 볼 내역이 가장 많은 학생
PICK = """
    with now as (select a.professor_key, a.student_key from svc.advisor_assignment a join svc.published_state p on p.active_slot = a.slot where a.university_id = %s and a.ended_on is null),
    chosen as (select professor_key from now group by 1 order by count(*) desc, 1 limit 1)
    select professor_key, student_key from now join chosen using (professor_key)
    order by (select count(*) from svc.lms_enrollment l where l.student_key = now.student_key) + (select count(*) from svc.internship i where i.student_key = now.student_key) desc, student_key limit 1"""


def people(con, found):
    """학생과 교수의 계정을 게시된 사람과 연결한다. 게시한 학생이 없는 대학의 realm을 돌려준다"""
    missing = []
    for realm, issuer, univ, _ in found:
        if univ is None:
            continue
        picked = con.execute(PICK, (univ,)).fetchone()
        if not picked:
            missing.append(realm)
            continue
        for (user, role), person in zip(PEOPLE.items(), picked):
            con.execute("""insert into svc.user_account (university_id, issuer, subject, role, person_key, display_name) values (%s, %s, %s, %s, %s, %s)
                on conflict (issuer, subject) do update set person_key = excluded.person_key""", (univ, issuer, subject(realm, user), role, person, user))
    return missing


def main():
    env = settings.load_env()
    if not env.get("SSO_USER_PASSWORD"):
        print(".env에 SSO_USER_PASSWORD가 없습니다. python3 scripts/init_env.py를 실행하면 더해집니다")
        return 2
    found, folder = realms(settings.universities().values(), env.get("KEYCLOAK_PORT", 8080)), settings.ROOT / ".local" / "keycloak"
    folder.mkdir(parents=True, exist_ok=True)
    for realm, _, univ, roles in found:
        text = json.dumps(settings_of(realm, [*roles, *(PEOPLE if univ else ()), STRANGER], env["SSO_USER_PASSWORD"], "http://localhost:3000"), ensure_ascii=False, indent=2)
        (folder / f"{realm}-realm.json").write_text(text, encoding="utf-8")
    with psycopg.connect(**settings.postgres(env, "SERVICE_PORT", 5434, dbname=service_db.NAME, user="postgres", password=env["SERVICE_ADMIN_PASSWORD"]), options="-c role=migrator") as con:
        for query, params in accounts(found):
            con.execute(query, params)
        missing = people(con, found)
    print(f"만들었습니다: {', '.join(r[0] for r in found)}. 로그인 서버를 시작하세요: docker compose --profile sso up -d --wait keycloak")
    print(f"로그인 이름: {', '.join([*STAFF, *PEOPLE])} (대학), {', '.join(PLATFORM)} (플랫폼). 비밀번호는 .env의 SSO_USER_PASSWORD")
    if missing:
        print(f"게시한 학생이 없어 학생과 교수 계정은 등록하지 못했습니다: {', '.join(missing)}. 게시한 뒤 다시 실행하세요")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
