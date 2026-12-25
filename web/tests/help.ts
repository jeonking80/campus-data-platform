import { test as base, type Page } from '@playwright/test'
import { Client } from 'pg'
import { COOKIE, seal, type Session } from '@/lib/session'

export const GAON = { issuer: 'demo:GAON', subject: 'UNIV_ADMIN' }
export const OPERATOR = { issuer: 'demo:PLATFORM', subject: 'DATA_OPERATOR' }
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

export const cookie = (session: Session, now?: number) => ({ name: COOKIE, value: seal(session, now), url: 'http://localhost:3101' })

/** 화면의 표. [[머리글], [줄], ...]. 접어 둔 표도 읽는다 */
export const table = (page: Page, name: string | RegExp) =>
  page.getByRole('region', { name, includeHidden: true }).locator('tr').evaluateAll((rows) => rows.map((r) => [...(r as HTMLTableRowElement).cells].map((c) => c.textContent?.trim() ?? '')))

export const test = base.extend<{ as: (session: Session, path?: string) => Promise<void> }>({
  as: async ({ page, context }, use) => {
    await use(async (session, path = '/dashboard') => {
      await context.addCookies([cookie(session)])
      await page.goto(path)
    })
  },
})
export { expect } from '@playwright/test'
