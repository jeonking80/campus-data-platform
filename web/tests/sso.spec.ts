import type { Page } from '@playwright/test'
import { type Claims, idp, jwt } from './idp'
import { expect, sql, test as base } from './help'

type Idp = Awaited<ReturnType<typeof idp>>

/** 시험마다 로그인 서버를 하나 띄워 가온대에 등록한다 */
const test = base.extend<{ server: Idp }>({
  server: async ({}, use) => {
    const server = await idp()
    await sql(`insert into svc.sso_config (issuer, university_id, client_id) values ($1, 1, 'campus-web')`, [server.issuer])
    await sql(`insert into svc.user_account (university_id, issuer, subject, role) values (1, $1, 'someone', 'UNIV_ADMIN')`, [server.issuer])
    await use(server)
    await sql(`delete from svc.user_account where issuer = $1`, [server.issuer])
    await sql(`delete from svc.sso_config where issuer = $1`, [server.issuer])
    await server.close()
  },
})

const start = (server: Idp) => `/login/sso?issuer=${encodeURIComponent(server.issuer)}`
const sessions = async (server: Idp) => (await sql(`select count(*)::int as n from svc.login_session join svc.user_account using (user_id) where issuer = $1`, [server.issuer]))[0].n
const now = () => Math.floor(Date.now() / 1000)

async function refused(page: Page, server: Idp, error = 'sso') {
  await expect(page).toHaveURL(`/login?error=${error}`)
  await expect(page.locator('.alert')).toBeVisible()
  expect((await page.context().cookies()).filter((c) => c.name === 'session')).toEqual([])
  expect(await sessions(server)).toBe(0)
  await page.goto('/dashboard')
  await expect(page).toHaveURL('/login')
}

test('대학을 고르면 그 대학의 로그인 서버를 거쳐 로그인하고, 로그아웃도 함께 한다', async ({ page, context, server }) => {
  await page.goto('/login')
  await page.locator(`a[href="${start(server)}"]`).click()
  await expect(page).toHaveURL('/dashboard')
  await expect(page.locator('.account')).toContainText('가온대학교 대학 관리자')
  const [asked] = server.asked
  expect(Object.fromEntries(asked!)).toMatchObject({ response_type: 'code', client_id: 'campus-web', scope: 'openid', code_challenge_method: 'S256', redirect_uri: 'http://localhost:3101/login/callback' })
  for (const name of ['state', 'nonce', 'code_challenge']) expect(asked!.get(name)?.length, name).toBeGreaterThan(20)
  // 다녀오는 동안 쓴 값은 지웠고, 세션 쿠키는 스크립트가 읽지 못한다
  const cookies = await context.cookies('http://localhost:3101/login/callback')
  expect(cookies.map((c) => c.name)).toEqual(['session'])
  expect(cookies[0]).toMatchObject({ httpOnly: true, secure: true, sameSite: 'Lax' })
  await page.getByRole('button', { name: '로그아웃' }).click()
  await expect(page).toHaveURL('/login')
  await expect.poll(() => server.asked.length).toBe(2)
  expect(Object.fromEntries(server.asked[1]!)).toEqual({ client_id: 'campus-web', post_logout_redirect_uri: 'http://localhost:3101/login' })
  expect(await sessions(server)).toBe(0)
})

const TOKENS: Record<string, (server: Idp) => void> = {
  'SSO-02 다른 키로 서명': (s) => (s.token = (c) => jwt(c, s.other)),
  'SSO-02 서명한 뒤에 내용을 고침': (s) => {
    s.subject = 'nobody'
    s.token = (c) => jwt(c, s.key).replace(/\.[^.]+\./, `.${Buffer.from(JSON.stringify({ ...c, sub: 'someone' })).toString('base64url')}.`)
  },
  'SSO-02 alg: none': (s) => (s.token = (c) => jwt(c, s.key, { alg: 'none' })),
  'SSO-02 서명을 뗌': (s) => (s.token = (c) => jwt(c, s.key).replace(/[^.]+$/, '')),
  'SSO-02 토큰이 없음': (s) => (s.token = () => undefined as unknown as string),
  'SSO-03 만료': (s) => (s.claims = (c) => ({ ...c, iat: now() - 600, exp: now() - 60 })),
  'SSO-03 아직 유효하지 않음': (s) => (s.claims = (c) => ({ ...c, nbf: now() + 600 })),
  'SSO-03 만료 시각이 없음': (s) => (s.claims = ({ exp, ...c }) => c),
  'SSO-04 다른 서비스의 토큰': (s) => (s.claims = (c) => ({ ...c, aud: 'other-app' })),
  'SSO-04 여러 서비스의 토큰이고 받은 곳이 다름': (s) => (s.claims = (c) => ({ ...c, aud: ['campus-web', 'other-app'], azp: 'other-app' })),
  'SSO-06 토큰의 발급자가 다름': (s) => (s.claims = (c) => ({ ...c, iss: 'https://idp.example/other' })),
  'SSO-07 nonce가 다름': (s) => (s.claims = (c) => ({ ...c, nonce: 'x'.repeat(43) })),
  'SSO-07 nonce가 없음': (s) => (s.claims = ({ nonce, ...c }) => c),
}
for (const [name, spoil] of Object.entries(TOKENS))
  test(`${name}: 거부한다`, async ({ page, server }) => {
    spoil(server)
    await page.goto(start(server))
    expect(server.exchanged).toBe(1) // 토큰을 받은 뒤에 거부했다
    await refused(page, server)
  })

test('SSO-05 토큰에 적힌 대학과 역할은 읽지 않는다', async ({ page, server }) => {
  const lie: Claims = { university: 'NURI', university_id: 2, role: 'PLATFORM_ADMIN', roles: ['PLATFORM_ADMIN'], realm_access: { roles: ['PLATFORM_ADMIN'] } }
  server.claims = (c) => ({ ...c, ...lie })
  await page.goto(start(server))
  await expect(page.locator('.account')).toContainText('가온대학교 대학 관리자')
  await expect(page.locator('body')).not.toContainText('누리대학교')
})

test('SSO-06 등록하지 않은 발급자로는 보내지 않는다', async ({ page, server }) => {
  const before = server.asked.length
  for (const issuer of [`${server.issuer}/`, `${server.issuer}/x`, 'https://evil.example', 'demo:GAON', 'javascript:alert(1)', '']) {
    const answer = await page.request.get(`/login/sso?issuer=${encodeURIComponent(issuer)}`, { maxRedirects: 0 })
    expect([answer.status(), answer.headers().location], issuer).toEqual([307, '/login?error=sso'])
  }
  expect(server.asked.length).toBe(before)
})

test('SSO-06 계정이 없거나 사용을 중지한 사람은 거부한다', async ({ page, server }) => {
  server.subject = 'nobody'
  await page.goto(start(server))
  await refused(page, server, 'account')
  server.subject = 'someone'
  await sql(`update svc.user_account set is_active = false where issuer = $1`, [server.issuer])
  await page.goto(start(server))
  await refused(page, server, 'account')
})

test('SSO-06 다른 대학의 같은 식별값과 섞이지 않는다', async ({ page, server }) => {
  const nuri = await idp()
  await sql(`insert into svc.sso_config (issuer, university_id, client_id) values ($1, 2, 'campus-web')`, [nuri.issuer])
  await sql(`insert into svc.user_account (university_id, issuer, subject, role) values (2, $1, 'someone', 'CAREER_STAFF')`, [nuri.issuer])
  await page.goto(start(nuri))
  await expect(page.locator('.account')).toContainText('누리대학교 취업지원 담당자')
  await page.goto(start(server))
  await expect(page.locator('.account')).toContainText('가온대학교 대학 관리자')
  await sql(`delete from svc.user_account where issuer = $1`, [nuri.issuer])
  await sql(`delete from svc.sso_config where issuer = $1`, [nuri.issuer])
  await nuri.close()
})

const RETURNS: Record<string, (url: URL) => void> = {
  'state가 다름': (url) => url.searchParams.set('state', 'x'.repeat(43)),
  'state가 없음': (url) => url.searchParams.delete('state'),
  '코드가 다름': (url) => url.searchParams.set('code', 'other'),
  '코드가 없음': (url) => url.searchParams.delete('code'),
  '로그인을 취소함': (url) => (url.searchParams.delete('code'), url.searchParams.set('error', 'access_denied')),
  '다른 발급자의 응답': (url) => url.searchParams.set('iss', 'https://idp.example/other'),
}
for (const [name, spoil] of Object.entries(RETURNS))
  test(`SSO-07 ${name}: 거부한다`, async ({ page, server }) => {
    server.back = (url) => (spoil(url), url)
    await page.goto(start(server))
    expect(server.exchanged).toBe(0)
    await refused(page, server)
  })

test('SSO-07 이 브라우저가 시작하지 않은 로그인과 한 번 쓴 응답은 받지 않는다', async ({ page, context, browser, server }) => {
  let answer = ''
  server.back = (url) => ((answer = url.href), url)
  const other = await browser.newPage()
  await other.goto(`http://localhost:3101${start(server)}`)
  await expect(other).toHaveURL('http://localhost:3101/dashboard')
  await page.goto(answer) // 남의 응답 주소를 열게 함
  await expect(page).toHaveURL('/login?error=sso')
  await other.goto(answer) // 같은 응답을 다시 씀. 이미 한 로그인은 그대로다
  await expect(other).toHaveURL('http://localhost:3101/login?error=sso')
  expect(await sessions(server)).toBe(1)
  // 고친 값은 쓰지 않는다
  server.back = (url) => ((answer = url.href), new URL('http://localhost:3101/none'))
  await page.goto(start(server))
  const trip = (await context.cookies('http://localhost:3101/login')).find((c) => c.name === 'login')!
  expect(trip).toMatchObject({ httpOnly: true, secure: true, sameSite: 'Lax', path: '/login' })
  const [body, mark] = trip.value.split('.')
  const value = JSON.parse(Buffer.from(body!, 'base64url').toString())
  const forged = Buffer.from(JSON.stringify({ ...value, expires: value.expires + 1 })).toString('base64url')
  await context.addCookies([{ ...trip, value: `${forged}.${mark}` }])
  await page.goto(answer)
  await expect(page).toHaveURL('/login?error=sso')
  await context.addCookies([trip])
  await page.goto(answer)
  await expect(page).toHaveURL('/dashboard')
})

test('SSO-08 SSO-09 로그인하면 세션이 바뀌고, 로그아웃한 세션은 다시 쓸 수 없다', async ({ page, context, server }) => {
  const session = async () => (await context.cookies()).find((c) => c.name === 'session')!
  await page.goto(start(server))
  const first = await session()
  await page.goto(start(server))
  const second = await session()
  expect(second.value).not.toBe(first.value)
  expect(await sessions(server)).toBe(1)
  await page.getByRole('button', { name: '로그아웃' }).click()
  await expect(page).toHaveURL('/login')
  for (const old of [first, second]) {
    await context.addCookies([old])
    await page.goto('/dashboard')
    await expect(page).toHaveURL('/login')
  }
})

test('SSO-10 역할을 바꾸거나 계정을 중지하면 다음 요청부터 적용된다', async ({ page, server }) => {
  await page.goto(start(server))
  await expect(page.locator('.account')).toContainText('대학 관리자')
  await expect(page.getByRole('link', { name: '데이터 운영' })).toBeVisible()
  await sql(`update svc.user_account set role = 'CAREER_STAFF' where issuer = $1`, [server.issuer])
  await page.reload()
  await expect(page.locator('.account')).toContainText('취업지원 담당자')
  await expect(page.getByRole('link', { name: '데이터 운영' })).toHaveCount(0)
  await sql(`update svc.user_account set is_active = false where issuer = $1`, [server.issuer])
  await page.reload()
  await expect(page).toHaveURL('/login')
})

test('로그인 서버가 답하지 않아도 로그아웃할 수 있다', async ({ page, server }) => {
  await page.goto(start(server))
  await expect(page).toHaveURL('/dashboard')
  await server.close()
  await page.getByRole('button', { name: '로그아웃' }).click()
  await expect(page).toHaveURL('/login')
  expect(await sessions(server)).toBe(0)
  await page.goto(start(server))
  await expect(page).toHaveURL('/login?error=sso')
})
