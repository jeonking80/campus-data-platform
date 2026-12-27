import { execFileSync } from 'node:child_process'
import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import AxeBuilder from '@axe-core/playwright'
import { asUser } from '@/lib/db'
import { CLOSED } from '../playwright.config'
import { hash } from '@/lib/session'
import { CAREER, cookie, expect, GAON, login, NURI, OPERATOR, PLATFORM, PROFESSOR, PROJECT, REAL_ADMIN, REAL_PLATFORM, sql, STUDENT, test } from './help'

test('체험 로그인과 로그아웃을 키보드로 할 수 있다', async ({ page, context }) => {
  await page.goto('/')
  await expect(page).toHaveURL('/login')
  const first = page.getByRole('button', { name: '가온대학교 대학 관리자' })
  const links = await page.locator('main a').count() // 함께 실행 중인 SSO 시험이 등록한 대학이 앞에 있을 수 있다
  for (let i = 0; i <= links; i++) await page.keyboard.press('Tab')
  await expect(first).toBeFocused()
  await page.keyboard.press('Tab')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL('/dashboard')
  await expect(page.locator('.account')).toContainText('가온대학교 취업지원 담당자')
  const saved = (await context.cookies()).find((c) => c.name === 'session')
  expect(saved).toMatchObject({ httpOnly: true, secure: true, sameSite: 'Lax' })
  await page.reload()
  await page.keyboard.press('Tab')
  await expect(page.getByRole('link', { name: '본문으로 건너뛰기' })).toBeFocused()
  await page.getByRole('button', { name: '로그아웃' }).press('Enter')
  await expect(page).toHaveURL('/login')
  await page.goto('/dashboard')
  await expect(page).toHaveURL('/login')
})

test('화면에 있는 체험 계정은 모두 DB에 있다', async ({ page }) => {
  await page.goto('/login')
  const count = await page.locator('.choices button').count()
  expect(count).toBe(12)
  for (let i = 0; i < count; i++) {
    await page.goto('/login')
    const button = page.locator('.choices button').nth(i)
    const name = await button.getAttribute('aria-label')
    await button.click()
    if (name?.endsWith(' 학생')) {
      await expect(page).toHaveURL(/\/students\/[0-9a-f-]{36}$/)
      await expect(page.locator('.account')).toContainText(name)
      continue
    }
    const [url, shown] = { '플랫폼 데이터 운영자': ['/operations', '원천별 상태 표'], '플랫폼 플랫폼 관리자': ['/admin/universities', '등록한 대학 표'] }[name ?? ''] ?? ['/dashboard', '']
    await expect(page).toHaveURL(url as string)
    await expect(page.locator('.account')).toContainText((name ?? '').replace(/^플랫폼 /, ''))
    await expect(shown ? page.getByRole('region', { name: shown }) : page.getByRole('article', { name: '취업률', exact: true })).toContainText(shown ? '누리대학교' : name?.endsWith(' 교수') ? /%|비공개/ : '%')
  }
})

test('없는 세션과 기한이 지난 세션은 받지 않는다', async ({ page, context }) => {
  const good = await login(GAON)
  const bad = [good.slice(1), `${good}A`, good.replace(/./, (c) => (c === 'A' ? 'B' : 'A')), hash(good).toString('base64url'), hash(good).toString('hex'), '.', await login(GAON, '-1 second')]
  for (const value of bad) {
    await context.addCookies([cookie(value)])
    await page.goto('/dashboard')
    await expect(page, value).toHaveURL('/login')
  }
  await context.addCookies([cookie(good)])
  await page.goto('/dashboard')
  await expect(page).toHaveURL('/dashboard')
})

test('SSO-08 SSO-09 로그인할 때마다 세션이 바뀌고, 끝난 세션은 다시 쓸 수 없다', async ({ page, context }) => {
  const session = async () => (await context.cookies()).find((c) => c.name === 'session')?.value ?? ''
  const usable = async (value: string) => (await page.request.get('/dashboard', { headers: { cookie: `session=${value}` }, maxRedirects: 0 })).status() === 200
  const planted = 'A'.repeat(43) // 공격자가 미리 심어 둔 값
  await context.addCookies([cookie(planted)])
  const seen = [planted]
  for (const name of ['가온대학교 대학 관리자', '가온대학교 대학 관리자', '누리대학교 취업지원 담당자']) {
    await page.goto('/login')
    await page.getByRole('button', { name }).click()
    await expect(page).toHaveURL('/dashboard')
    const now = await session()
    expect(seen).not.toContain(now)
    expect([await usable(now), await usable(seen.at(-1)!)]).toEqual([true, false]) // 앞 세션은 끝났다
    seen.push(now)
  }
  // 만료 시각은 8시간 뒤이고, DB에는 토큰이 아니라 해시만 있다
  const [saved] = await sql(`select extract(epoch from expires_at - created_at)::int as seconds, to_jsonb(s)::text as row from svc.login_session s where token_hash = $1`, [hash(seen.at(-1)!)])
  expect(saved.seconds).toBe(8 * 3600)
  expect(saved.row).not.toContain(seen.at(-1))
  await page.getByRole('button', { name: '로그아웃' }).click()
  await expect(page).toHaveURL('/login')
  expect(await session()).toBe('')
  expect(await usable(seen.at(-1)!)).toBe(false)
})

test('사용을 중지한 계정은 로그인한 상태여도 바로 막힌다', async ({ page, as }) => {
  await as({ issuer: 'demo:GAON', subject: 'LEAVER' })
  await expect(page).toHaveURL('/dashboard')
  await sql(`update svc.user_account set is_active = false where subject = 'LEAVER'`)
  await page.reload()
  await expect(page).toHaveURL('/login')
})

/** 로그인 양식을 브라우저 없이 보낸다 */
async function post(request: import('@playwright/test').APIRequestContext, origin: string, target: string, account: string) {
  const html = await (await request.get('http://localhost:3101/login')).text()
  const action = /name="(\$ACTION_ID_\w+)"/.exec(html)?.[1]
  expect(action).toBeTruthy()
  return request.post(`${target}/login`, { headers: { origin }, multipart: { [action as string]: '', account }, maxRedirects: 0 })
}

test('정하지 않은 계정, 다른 사이트에서 보낸 양식, 꺼 둔 체험 로그인은 거부한다', async ({ page, request }) => {
  const self = 'http://localhost:3101'
  const off = `http://localhost:${CLOSED}`
  const cookies = async (response: Promise<import('@playwright/test').APIResponse>) => (await response).headers()['set-cookie']
  expect(await cookies(post(request, self, self, 'GAON:UNIV_ADMIN'))).toContain('session=')
  expect(await cookies(post(request, self, self, 'GAON:LEAVER'))).toBeUndefined()
  expect(await cookies(post(request, 'https://other.example', self, 'GAON:UNIV_ADMIN'))).toBeUndefined()
  expect(await cookies(post(request, off, off, 'GAON:UNIV_ADMIN'))).toBeUndefined()
  // 끄기 전에 로그인한 체험 계정도 막는다
  const before = await request.get(`${off}/dashboard`, { headers: { cookie: `session=${await login(GAON)}` }, maxRedirects: 0 })
  expect([before.status(), before.headers().location]).toEqual([307, '/login'])
  await page.goto(`${off}/login`)
  await expect(page.locator('.alert')).toHaveText('로그인할 방법이 아직 설정되지 않았습니다.')
  await expect(page.locator('.choices')).toHaveCount(0)
  // SSO를 켜지 않은 서버는 로그인 서버로 보내지도, 돌아온 응답을 받지도 않는다
  for (const path of ['/login/sso?issuer=https%3A%2F%2Fidp.example', '/login/callback?code=x&state=x']) {
    const answer = await request.get(`${off}${path}`, { maxRedirects: 0 })
    expect([answer.status(), answer.headers().location], path).toEqual([307, '/login?error=sso'])
  }
})

test('접속을 나눠 써도 다른 대학의 값이 보이지 않는다', async ({ playwright }) => {
  const users = await Promise.all([GAON, NURI].map(async (u) => playwright.request.newContext({ baseURL: 'http://localhost:3101', extraHTTPHeaders: { cookie: `session=${await login(u)}` } })))
  const pages = await Promise.all(Array.from({ length: 60 }, async (_, i) => (await users[i % 2]!.get('/dashboard')).text()))
  pages.forEach((html, i) => {
    expect(html).toContain(['가온대학교', '누리대학교'][i % 2])
    expect(html).not.toContain(['누리대학교', '가온대학교'][i % 2])
    expect(html.includes('전년과 비교하는 학과')).toBe(i % 2 === 0)
  })
})

test('화면의 조회는 읽기만 하고, 끝나면 권한이 남지 않는다', async () => {
  const context = `select current_setting('app.role', true) as role, svc.ctx_university() as university`
  expect((await asUser(await login(GAON), async (db) => (await db.query(context)).rows[0]))).toEqual({ role: 'UNIV_ADMIN', university: 1 })
  for (const write of [`update svc.user_account set is_active = false`, `insert into svc.university values (99, 'X', 'X', 'KR-11')`])
    await expect(asUser(await login(GAON), (db) => db.query(write))).rejects.toMatchObject({ code: '25006' })
  let kept: import('pg').PoolClient | undefined
  await asUser(await login(NURI), async (db) => void (kept = db))
  const { rows } = await kept!.query(`${context}, (select count(*)::int from svc.metric_value) as visible`)
  expect(rows[0]).toEqual({ role: '', university: null, visible: 0 })
  expect(await asUser('NOBODY', async () => 1)).toBeNull()
})

const PAGES = [['/login?error=account', GAON], ['/dashboard', GAON], ['/dashboard?year=2025', GAON], ['/dashboard', NURI], ['/dashboard', { ...GAON, issuer: 'demo:EMPTY' }], ['/none', GAON], ['/operations', OPERATOR], ['/operations?day=2026-12-19', GAON], ['/operations', CAREER], ['/students', CAREER], ['/students', PROFESSOR], ['/students', STUDENT], ['/students', GAON], ['/students', { ...GAON, issuer: 'demo:EMPTY' }], ['/dashboard', PROFESSOR],
  ['/industry', PROJECT], ['/industry', NURI], ['/industry?year=2024', GAON], ['/industry', CAREER], ['/industry/WEIGHTED_EMP_RATE', GAON], ['/industry/INTERN_COMPLETION_RATE', PROJECT], ['/industry/companies', GAON], ['/industry/companies', PROJECT], ['/industry/upload', PROJECT], ['/industry/upload', GAON],
  ['/ai', GAON], ['/ai', STUDENT],
  ['/admin/universities', PLATFORM], ['/admin/universities', REAL_PLATFORM], ['/admin/sso', REAL_PLATFORM], ['/admin/accounts', REAL_PLATFORM], ['/admin/changes', REAL_PLATFORM], ['/admin/accounts', GAON], ['/admin/accounts', REAL_ADMIN], ['/admin/accounts/ID', REAL_ADMIN], ['/admin/access', GAON], ['/admin/access?student=x', GAON], ['/admin/changes', GAON], ['/admin', CAREER]] as const
for (const [path, user] of PAGES)
  for (const colorScheme of ['light', 'dark'] as const)
    test(`WEB-06 WEB-07 접근성 오류가 없고 휴대전화 너비에서 넘치지 않는다: ${path} ${user.issuer} ${user.subject} ${colorScheme}`, async ({ page, as }) => {
      await page.emulateMedia({ colorScheme })
      for (const width of [390, 1280]) {
        await page.setViewportSize({ width, height: 844 })
        await as(user, path.replace('ID', String((await sql(`select user_id from svc.user_account where issuer = $1 and subject = 'CAREER_STAFF'`, [REAL_ADMIN.issuer]))[0].user_id)))
        await page.locator('details, [role=tabpanel]').evaluateAll((all) => all.forEach((d) => (d.setAttribute('open', ''), d.removeAttribute('hidden'))))
        expect((await new AxeBuilder({ page }).analyze()).violations.map((v) => [v.id, v.impact, v.nodes.map((n) => n.html)]), `${width}`).toEqual([])
        expect(await page.evaluate(() => document.documentElement.scrollWidth), `${width}`).toBe(width)
      }
    })

const files = (folder: string): string[] => readdirSync(folder, { withFileTypes: true, recursive: true }).filter((f) => f.isFile()).map((f) => join(f.parentPath, f.name))

test('NEO-05 브라우저로 보내는 것에 비밀값과 서버 코드가 없다', async ({ page, as }) => {
  const bodies: Promise<string>[] = []
  // 끝까지 받은 응답만 모은다. 도중에 끊긴 응답의 본문은 기다려도 오지 않는다
  page.on('requestfinished', (request) => bodies.push(request.response().then(async (r) => JSON.stringify(r?.headers()) + (await r?.text().catch(() => '')))))
  await as(GAON)
  for (const path of ['/dashboard', '/operations', '/ai', '/admin/accounts', '/login']) await page.goto(path, { waitUntil: 'networkidle' })
  const received = await Promise.all(bodies)
  const { password, username, port } = new URL(process.env.DATABASE_URL as string)
  const secrets = [password, username, process.env.SESSION_SECRET as string, 'DATABASE_URL', 'SESSION_SECRET', 'session_lookup', 'postgresql://', 'fake-llm-key-for-test', 'LLM_API_KEY', 'suppressed가 true', `127.0.0.1:${port}`, 'demo:GAON']
  const built = files('.next/static').map((f) => readFileSync(f, 'utf8'))
  expect(built.length).toBeGreaterThan(5)
  expect(received.length).toBeGreaterThan(5)
  expect(received.join()).toContain('격리 사유') // 화면의 내용까지 모았다
  for (const secret of secrets) expect([...built, ...received].some((text) => text.includes(secret)), secret).toBe(false)
})

test('NEO-05 저장소에 비밀값이 없다', () => {
  const git = (...args: string[]) => {
    try {
      return execFileSync('git', args, { cwd: '..', encoding: 'utf8' })
    } catch (e) {
      if ((e as { status: number }).status === 1) return '' // 찾은 것이 없음
      throw e
    }
  }
  expect(git('ls-files').split('\n').filter((f) => /(^|\/)\.env(?!\.example$)/.test(f))).toEqual([])
  // 개인 키, AWS 접근 키, Neon 비밀번호, 비밀번호가 든 접속 주소
  expect(git('grep', '-lE', '-e', '-----BEGIN [A-Z ]*PRIVATE KEY', '-e', '(AKIA|ASIA)[0-9A-Z]{16}', '-e', 'npg_[A-Za-z0-9]{8}', '-e', 'postgres(ql)?://[^:/ ]+:[A-Za-z0-9]{8,}@')).toBe('')
  // 이 컴퓨터에서 실제로 쓰는 값
  for (const file of ['../.env', '.env.local'].filter(existsSync))
    for (const value of readFileSync(file, 'utf8').split('\n').filter((l) => !/^(APP_URL|LLM_BASE_URL|LLM_MODEL)=/.test(l)).map((l) => l.slice(l.indexOf('=') + 1)).filter((v) => v.length >= 16)) expect(git('grep', '-lF', '-e', value), file).toBe('')
})
