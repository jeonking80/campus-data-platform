import { test as base, type Page } from '@playwright/test'
import { Client } from 'pg'
import { COOKIE, hash, newToken } from '@/lib/session'

export type Account = { issuer: string; subject: string }

export const GAON = { issuer: 'demo:GAON', subject: 'UNIV_ADMIN' }
export const OPERATOR = { issuer: 'demo:PLATFORM', subject: 'DATA_OPERATOR' }
export const PROFESSOR = { issuer: 'demo:GAON', subject: 'PROFESSOR' }
export const CAREER = { issuer: 'demo:GAON', subject: 'CAREER_STAFF' }
export const PROJECT = { issuer: 'demo:GAON', subject: 'PROJECT_STAFF' }
export const STUDENT = { issuer: 'demo:GAON', subject: 'STUDENT' }
export const PLATFORM = { issuer: 'demo:PLATFORM', subject: 'PLATFORM_ADMIN' }
/** 체험 계정이 아닌 관리자. 게시 전 대학교(8번)와 플랫폼 */
export const REAL_ADMIN = { issuer: 'https://idp.example/empty', subject: 'UNIV_ADMIN' }
export const REAL_PLATFORM = { issuer: 'https://idp.example/platform', subject: 'PLATFORM_ADMIN' }
export const NURI = { issuer: 'demo:NURI', subject: 'UNIV_ADMIN' }

/** 화면과 다른 길로 읽은 정답. RLS와 앱의 코드를 거치지 않는다 */
export async function sql(query: string, params: unknown[] = []): Promise<any[]> {
  const db = new Client({ connectionString: process.env.TEST_ADMIN_URL })
  await db.connect()
  try {
    return (await db.query(query, params)).rows
  } finally {
    await db.end()
  }
}

/** 로그인 화면을 거치지 않고 만든 세션의 토큰. left: 남은 시간 */
export async function login({ issuer, subject }: Account, left = '8 hours'): Promise<string> {
  const token = newToken()
  await sql(`insert into svc.login_session (token_hash, user_id, expires_at) select $1, user_id, now() + $2::interval from svc.user_account where issuer = $3 and subject = $4`, [hash(token), left, issuer, subject])
  return token
}

/** 이 시험만 쓰는 새 계정. 열람 기록을 다른 시험과 섞이지 않게 센다. 교수와 학생은 원래 계정과 같은 사람이다 */
export async function fresh({ issuer, subject }: Account): Promise<Account & { id: number }> {
  const name = newToken()
  const [made] = await sql(`insert into svc.user_account (university_id, issuer, subject, role, person_key, display_name) select university_id, issuer, $1, role, person_key, left($1, 12) from svc.user_account where issuer = $2 and subject = $3 returning user_id`, [name, issuer, subject])
  return { issuer, subject: name, id: made.user_id }
}

export const cookie = (value: string) => ({ name: COOKIE, value, url: 'http://localhost:3101' })

/** 화면의 표. [[머리글], [줄], ...]. 접어 둔 표도 읽는다 */
export const table = (page: Page, name: string | RegExp) =>
  page.getByRole('region', { name, includeHidden: true }).locator('tr').evaluateAll((rows) => rows.map((r) => [...(r as HTMLTableRowElement).cells].map((c) => c.textContent?.trim() ?? '')))

export const test = base.extend<{ as: (account: Account, path?: string) => Promise<void> }>({
  as: async ({ page, context }, use) => {
    await use(async (account, path = '/dashboard') => {
      await context.addCookies([cookie(await login(account))])
      await page.goto(path)
    })
  },
})
export { expect } from '@playwright/test'
