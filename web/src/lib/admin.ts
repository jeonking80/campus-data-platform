import type { PoolClient } from 'pg'
import { ROLES, type Role } from './roles'
import { SIDO } from './students'

/** 시스템 관리 화면의 조회와 변경. 무엇을 보고 바꿀 수 있는지는 RLS가 정하고, 변경 이력은 DB의 트리거가 남긴다 (데이터 설계서 10장) */

export const PAGE = 50
/** 화면에서 만들고 서로 바꿀 수 있는 역할. 학생과 교수는 학사의 사람과 이어야 하므로 명단으로 등록한다 */
export const STAFF: Role[] = ['CAREER_STAFF', 'PROJECT_STAFF', 'UNIV_ADMIN']

// ── 대학, SSO 설정 ──
export type University = { university_id: number; code: string; name: string; sido_code: string; issuers: number }
export const universities = async (db: PoolClient): Promise<University[]> =>
  (await db.query(`select university_id, code, name, sido_code, (select count(*)::int from svc.sso_config c where c.university_id = u.university_id and c.issuer not like 'demo:%') as issuers from svc.university u order by university_id`)).rows

export type Issuer = { issuer: string; university_id: number | null; university: string | null; client_id: string }
/** 체험 로그인의 발급자는 로그인 서버가 아니므로 뺀다 */
export const issuers = async (db: PoolClient): Promise<Issuer[]> =>
  (await db.query(`select issuer, university_id, u.name as university, client_id from svc.sso_config left join svc.university u using (university_id) where issuer not like 'demo:%' order by university_id nulls first, issuer`)).rows

// ── 계정 ──
export type Account = { user_id: number; university: string | null; issuer: string; subject: string; role: Role; display_name: string; is_active: boolean; person: boolean }
export type AccountFilter = { q: string; role: string; state: string }
export const STATES: Record<string, string> = { active: '사용 중', stopped: '중지됨' }

const ACCOUNT = `select user_id, u.name as university, issuer, subject, role, display_name, is_active, person_key is not null as person from svc.user_account left join svc.university u using (university_id)`

export async function accounts(db: PoolClient, { q, role, state }: AccountFilter, page: number): Promise<Account[]> {
  const { rows } = await db.query(
    `${ACCOUNT} where ($1 = '' or strpos(display_name, $1) > 0 or starts_with(subject, $1)) and ($2 = '' or role = $2) and ($3 = '' or is_active = ($3 = 'active'))
     order by person_key is not null, university_id nulls first, user_id limit $4 offset $5`,
    [q, role, state, PAGE + 1, (page - 1) * PAGE],
  )
  return rows
}

export const account = async (db: PoolClient, id: number): Promise<Account | undefined> => (await db.query(`${ACCOUNT} where user_id = $1`, [id])).rows[0]

// ── 열람 기록 ──
export const RESOURCES: Record<string, string> = { STUDENT_DETAIL: '상세 열람', STUDENT_DOWNLOAD: '엑셀 내려받기' }
export type AccessFilter = { from: string; to: string; role: string; resource: string; student: string }
export type Access = { accessed_at: Date; user_id: number; display_name: string | null; role: Role; resource: string; client_ip: string | null; students: number; student_key: string }

/** 한 번에 본 것을 한 줄로 묶는다. 한 번의 내려받기는 모든 학생의 시각이 같다. student가 있으면 그 학생이 들어 있는 것만 */
export async function accesses(db: PoolClient, f: AccessFilter, page: number): Promise<Access[]> {
  const { rows } = await db.query(
    `with span as (select * from svc.access_log where accessed_at >= ($1::date)::timestamp at time zone 'Asia/Seoul' and accessed_at < ($2::date + 1)::timestamp at time zone 'Asia/Seoul'),
     found as (select accessed_at, user_id, role, resource, client_ip, count(*)::int as students, min(student_key::text) as student_key from span
       where ($3 = '' or role = $3) and ($4 = '' or resource = $4) and ($5 = '' or (accessed_at, user_id) in (select accessed_at, user_id from span where student_key = nullif($5, '')::uuid))
       group by accessed_at, user_id, role, resource, client_ip order by accessed_at desc, user_id limit $6 offset $7)
     select found.*, host(client_ip) as client_ip, a.display_name from found left join svc.user_account a using (user_id) order by accessed_at desc, user_id`,
    [f.from, f.to, f.role, f.resource, f.student, PAGE + 1, (page - 1) * PAGE],
  )
  return rows
}

// ── 변경 이력 ──
type Values = Record<string, string | number | boolean | null>
export type Change = {
  change_id: string; changed_at: Date; university: string | null; user_id: number | null; by: string | null; role: Role | null; client_ip: string | null
  target: 'university' | 'sso_config' | 'user_account'; target_key: string; name: string | null; action: 'INSERT' | 'UPDATE' | 'DELETE'; before: Values | null; after: Values | null
}

/** id가 있으면 그 계정의 이력만 */
export async function changes(db: PoolClient, page: number, id: number | null = null): Promise<Change[]> {
  const { rows } = await db.query(
    `select change_id, changed_at, u.name as university, c.user_id, who.display_name as by, c.role, host(client_ip) as client_ip, target, target_key,
       case target when 'user_account' then t.display_name when 'university' then (select name from svc.university where university_id::text = target_key) end as name, action, before, after
     from svc.change_log c left join svc.university u on u.university_id = c.university_id left join svc.user_account who on who.user_id = c.user_id
       left join svc.user_account t on target = 'user_account' and t.user_id::text = target_key
     where $1::int is null or (target = 'user_account' and target_key = $1::text) order by change_id desc limit $2 offset $3`,
    [id, PAGE + 1, (page - 1) * PAGE],
  )
  return rows
}

const COLUMNS: Record<string, string> = {
  role: '역할', display_name: '이름', is_active: '상태', code: '코드', name: '이름', sido_code: '지역', client_id: '클라이언트 ID', issuer: '발급자', university_id: '대학 번호', subject: '사용자 식별값', person_key: '학사의 사람',
}
function shown(column: string, value: Values[string] | undefined): string {
  if (value === null || value === undefined || value === '') return '없음'
  if (column === 'role') return ROLES[value as Role] ?? String(value)
  if (column === 'is_active') return value ? '사용 중' : '중지됨'
  if (column === 'sido_code') return SIDO[String(value)] ?? String(value)
  return String(value)
}

/** 바뀐 것을 한 줄씩. 등록하거나 지운 것은 대상의 이름에 없는 값만 */
export function describe({ action, target, before, after }: Change): string[] {
  const columns = Object.keys(COLUMNS).filter((c) => c in (after ?? before ?? {}))
  if (action === 'UPDATE') return columns.map((c) => `${COLUMNS[c]}: ${shown(c, before?.[c])} → ${shown(c, after?.[c])}`)
  const all = (action === 'INSERT' ? after : before) ?? {}
  const known = { university: ['university_id', 'name'], sso_config: ['issuer'], user_account: ['university_id', 'is_active'] }[target]
  return columns.filter((c) => all[c] !== null && all[c] !== '' && !known.includes(c)).map((c) => `${COLUMNS[c]}: ${shown(c, all[c])}`)
}

/** 여는 쪽의 번호. 틀린 값은 첫 쪽 */
export const pageNumber = (asked: unknown) => Math.min(10_000, Math.max(1, Math.trunc(Number(asked)) || 1))
