'use server'

import { refresh } from 'next/cache'
import { redirect } from 'next/navigation'
import { STAFF } from '@/lib/admin'
import { tryCurrentUser } from '@/lib/current'
import { DemoReadOnly } from '@/lib/db'
import type { Role } from '@/lib/roles'
import { ACCOUNT_SEARCH, remember } from '@/lib/search'
import { answers, isIssuer } from '@/lib/sso'
import { SIDO } from '@/lib/students'

/** 저장한 결과. 화면의 양식 아래에 보인다 */
export type Result = { ok: boolean; message: string } | null

const NOT_YOURS = '이 항목은 바꿀 수 없습니다.'
/** DB가 거부한 이유 */
const REFUSED: Record<string, string> = {
  '23505': '이미 등록되어 있습니다.',
  '23503': '이 설정을 쓰는 계정이 있어 바꿀 수 없습니다.',
  '40001': '다른 사람이 먼저 바꿨습니다. 화면을 새로 고친 뒤 다시 시도하세요.',
  '42501': NOT_YOURS,
}

/** 현재 사용자의 권한으로 바꾼다. work는 바꾼 행의 수나, 바꾸지 않은 이유를 돌려준다 */
async function save(work: (...args: Parameters<Parameters<typeof tryCurrentUser<number | string>>[0]>) => Promise<number | string>): Promise<Result> {
  let found: { value: number | string } | null
  try {
    found = await tryCurrentUser(work, 'manage')
  } catch (error) {
    if (error instanceof DemoReadOnly) return { ok: false, message: '체험 계정으로는 볼 수만 있습니다.' }
    const message = REFUSED[(error as { code?: string }).code ?? '']
    if (!message) throw error
    return { ok: false, message }
  }
  if (!found) redirect('/login')
  if (typeof found.value === 'string') return { ok: false, message: found.value }
  if (found.value === 0) return { ok: false, message: NOT_YOURS }
  refresh()
  return { ok: true, message: '저장했습니다.' }
}

const wrong = (message: string): Result => ({ ok: false, message })
/** 앞뒤 공백을 뺀 한 줄. 비었거나 길거나 줄바꿈 등이 있으면 '' */
function line(form: FormData, name: string, limit: number): string {
  const text = form.get(name)
  const value = typeof text === 'string' ? text.normalize('NFC').trim() : ''
  return value.length <= limit && !/\p{C}/u.test(value) ? value : ''
}
const number = (form: FormData, name: string) => (/^[1-9]\d{0,8}$/.test(String(form.get(name))) ? Number(form.get(name)) : 0)

// ── 대학 ──
export async function addUniversity(_: Result, form: FormData): Promise<Result> {
  const [id, code, name, sido] = [number(form, 'id'), line(form, 'code', 20), line(form, 'name', 50), line(form, 'sido', 5)]
  if (!id || id > 9999) return wrong('대학 번호는 1부터 9999까지의 숫자입니다.')
  if (!/^[A-Z][A-Z0-9_]+$/.test(code)) return wrong('코드는 영문 대문자로 시작하고 대문자, 숫자, 밑줄만 쓸 수 있습니다.')
  if (!name || !(sido in SIDO)) return wrong('이름과 지역을 확인하세요.')
  return save(async (db) => (await db.query('insert into svc.university (university_id, code, name, sido_code) values ($1, $2, $3, $4)', [id, code, name, sido])).rowCount ?? 0)
}

export async function editUniversity(_: Result, form: FormData): Promise<Result> {
  const [name, sido] = [line(form, 'name', 50), line(form, 'sido', 5)]
  if (!name || !(sido in SIDO)) return wrong('이름과 지역을 확인하세요.')
  return save(async (db) => (await db.query('update svc.university set name = $2, sido_code = $3 where university_id = $1', [number(form, 'id'), name, sido])).rowCount ?? 0)
}

// ── SSO 설정 ──
/** 등록할 발급자와 클라이언트. 이 서비스가 주소에 접속해 보므로 권한을 먼저 확인한다 */
async function checked(form: FormData): Promise<Result | { issuer: string; client: string }> {
  const [issuer, client] = [line(form, 'issuer', 300), line(form, 'client', 100)]
  if (!isIssuer(issuer)) return wrong('발급자는 https://로 시작하는 주소입니다. 물음표 뒤는 적지 않습니다.')
  if (!client) return wrong('클라이언트 ID를 적으세요.')
  const allowed = await save(async (_db, user) => (user.role === 'PLATFORM_ADMIN' ? 1 : 0))
  if (!allowed?.ok) return allowed
  return (await answers(issuer, client)) ? { issuer, client } : wrong('로그인 서버에서 설정을 읽지 못했습니다. 주소와, 서버가 스스로 밝힌 발급자가 같은지 확인하세요.')
}

export async function addIssuer(_: Result, form: FormData): Promise<Result> {
  const found = await checked(form)
  if (!found || 'ok' in found) return found
  const university = form.get('university') === 'platform' ? null : number(form, 'university')
  if (university === 0) return wrong('대학을 고르세요.')
  return save(async (db) => {
    const known = university === null || (await db.query('select from svc.university where university_id = $1', [university])).rowCount
    if (!known) return '대학을 고르세요.'
    return (await db.query('insert into svc.sso_config (issuer, university_id, client_id) values ($1, $2, $3)', [found.issuer, university, found.client])).rowCount ?? 0
  })
}

export async function editIssuer(_: Result, form: FormData): Promise<Result> {
  const found = await checked(form)
  if (!found || 'ok' in found) return found
  return save(async (db) => (await db.query(`update svc.sso_config set issuer = $2, client_id = $3 where issuer = $1 and issuer not like 'demo:%'`, [String(form.get('id')), found.issuer, found.client])).rowCount ?? 0)
}

// ── 계정 ──
export async function searchAccounts(form: FormData) {
  redirect(await remember(form, ACCOUNT_SEARCH, ['role', 'state']))
}

/** 대학 관리자는 자기 대학의 직원을, 플랫폼 관리자는 고른 로그인 서버의 대학 관리자나 데이터 운영자를 등록한다. 소속은 발급자가 정한다 */
export async function addAccount(_: Result, form: FormData): Promise<Result> {
  const [subject, name, role] = [line(form, 'subject', 255), line(form, 'name', 50), form.get('role') as Role]
  if (!subject || !name) return wrong('이름과 사용자 식별값을 확인하세요.')
  return save(async (db, user) => {
    if (user.role === 'PLATFORM_ADMIN') {
      const { rowCount } = await db.query(
        `insert into svc.user_account (university_id, issuer, subject, role, display_name)
         select university_id, issuer, $2, case when university_id is null then 'DATA_OPERATOR' else 'UNIV_ADMIN' end, $3 from svc.sso_config where issuer = $1 and issuer not like 'demo:%'`,
        [String(form.get('issuer')), subject, name],
      )
      return rowCount || '로그인 서버를 고르세요.'
    }
    if (!STAFF.includes(role)) return '역할을 고르세요.'
    return (await db.query('insert into svc.user_account (university_id, issuer, subject, role, display_name) values (svc.ctx_university(), $1, $2, $3, $4)', [user.issuer, subject, role, name])).rowCount ?? 0
  })
}

export async function renameAccount(_: Result, form: FormData): Promise<Result> {
  const name = line(form, 'name', 50)
  if (!name) return wrong('이름을 확인하세요.')
  return save(async (db) => (await db.query('update svc.user_account set display_name = $2 where user_id = $1', [number(form, 'id'), name])).rowCount ?? 0)
}

export async function changeRole(_: Result, form: FormData): Promise<Result> {
  const role = form.get('role') as Role
  if (!STAFF.includes(role)) return wrong('역할을 고르세요.')
  return save(async (db) => (await db.query('update svc.user_account set role = $2 where user_id = $1 and person_key is null and university_id is not null', [number(form, 'id'), role])).rowCount ?? 0)
}

export async function setActive(_: Result, form: FormData): Promise<Result> {
  return save(async (db) => (await db.query('update svc.user_account set is_active = $2 where user_id = $1', [number(form, 'id'), form.get('active') === 'true'])).rowCount ?? 0)
}
