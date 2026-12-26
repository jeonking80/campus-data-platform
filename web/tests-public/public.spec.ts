import { type APIRequestContext, type Browser, expect, type Page, test } from '@playwright/test'
import { LOCAL } from '../public.config'

const PLACES = ['가온대학교', '누리대학교']
const STAFF = ['대학 관리자', '취업지원 담당자', '사업단 담당자']
const ACCOUNTS = [...PLACES.flatMap((p) => STAFF.map((s) => `${p} ${s}`)), '플랫폼 플랫폼 관리자', '플랫폼 데이터 운영자']

/** 공개 주소는 사람이 보는 속도로 연다. 막혔으면 화면의 차이로 보지 않고 바로 알린다 */
async function open(page: Page, url: string) {
  if (!url.startsWith(LOCAL)) await page.waitForTimeout(2000)
  const answer = await page.goto(url)
  if (answer?.headers()['x-vercel-mitigated']) throw new Error('Vercel이 자동 접속으로 보고 막았습니다. 몇 분 뒤에 다시 실행하세요')
}

async function login(page: Page, name: string, base = '') {
  await open(page, `${base}/login`)
  await page.getByRole('button', { name, exact: true }).click()
  await page.waitForURL(/dashboard|operations|admin/)
}

/** 메뉴와 고르는 칸을 따라 볼 수 있는 화면을 모두 열고, 주소마다 화면의 글자를 모은다 */
async function read(page: Page) {
  const seen = new Map<string, string>()
  const next = [new URL(page.url()).pathname]
  for (let path = next.shift(); path; path = next.shift()) {
    // 학생 상세는 아직 공개 데모에 올리지 않았다. 관리 화면은 로컬에만 SSO 계정과 그 이력이 있어 아래에서 따로 본다
    if (seen.has(path) || path.startsWith('/students') || path.startsWith('/admin')) continue
    await open(page, new URL(path, page.url()).href)
    await page.locator('details').evaluateAll((all) => all.forEach((d) => ((d as HTMLDetailsElement).open = true)))
    seen.set(path, await page.locator('body').innerText())
    const links = await page.locator('a[href^="/"], a[href^="?"]').evaluateAll((all) => all.map((a) => (a as HTMLAnchorElement).pathname + (a as HTMLAnchorElement).search))
    const picks = await page.locator('select').evaluateAll((all) => all.flatMap((s) => [...(s as HTMLSelectElement).options].map((o) => `${location.pathname}?${(s as HTMLSelectElement).name}=${o.value}`)))
    next.push(...links, ...picks)
  }
  return Object.fromEntries([...seen].sort())
}

for (const name of ACCOUNTS.filter((a) => a !== '플랫폼 플랫폼 관리자')) // 볼 수 있는 것이 관리 화면뿐이다
  test(`공개 화면이 같은 결과를 올린 로컬 화면과 같다: ${name}`, async ({ page, browser }) => {
    await login(page, name)
    const shown = await read(page)
    const local = await browser.newPage()
    await login(local, name, LOCAL)
    const want = await read(local)
    expect(shown).toEqual(want)
    const text = Object.values(shown).join()
    expect(text).toContain('가상 데이터')
    expect(PLACES.filter((p) => text.includes(p))).toEqual(name.startsWith('플랫폼') ? PLACES : [name.split(' ')[0]])
    console.log(`${name}: 화면 ${Object.keys(shown).length}개`)
  })

for (const [name, menus] of [['가온대학교 대학 관리자', ['계정', '열람 기록', '변경 이력']], ['플랫폼 플랫폼 관리자', ['대학', 'SSO 설정', '계정', '변경 이력']]] as const)
  test(`WEB-05 관리 화면은 보기만 하고, 꺼 둔 단추를 켜서 보내도 거부한다: ${name}`, async ({ page }) => {
    await login(page, name)
    await open(page, new URL('/admin', page.url()).href)
    const links = page.getByRole('navigation', { name: '시스템 관리' }).getByRole('link')
    expect(await links.allInnerTexts()).toEqual(menus)
    for (const link of await links.evaluateAll((all) => all.map((a) => (a as HTMLAnchorElement).href))) {
      await open(page, link)
      await expect(page.locator('.alert')).toContainText('체험 계정으로는 볼 수만 있습니다')
      for (const button of await page.locator('main form:not([role=search]) button').all()) await expect(button).toBeDisabled()
    }
    await open(page, new URL('/admin/accounts', page.url()).href)
    const before = await page.locator('table').innerText()
    await page.locator('table a').last().click()
    await page.waitForURL(/accounts\/\d+/)
    const form = page.getByRole('form', { name: '이름 바꾸기' })
    await form.locator('fieldset').evaluate((f) => ((f as HTMLFieldSetElement).disabled = false))
    await form.getByRole('textbox').fill('바뀌면 안 됨')
    await form.getByRole('button').click()
    await expect(form.getByRole('status')).toHaveText('체험 계정으로는 볼 수만 있습니다.')
    await open(page, new URL('/admin/accounts', page.url()).href)
    expect(await page.locator('table').innerText()).toBe(before)
  })

async function session(browser: Browser, name: string): Promise<APIRequestContext> {
  const page = await browser.newPage()
  await login(page, name)
  return page.context().request
}

test('NEO-02 풀러가 접속을 나눠 써도 다른 대학의 값이 보이지 않는다', async ({ browser }) => {
  const users = await Promise.all(PLACES.map((p) => session(browser, `${p} 대학 관리자`)))
  for (let round = 0; round < 4; round++) {
    const pages = await Promise.all(Array.from({ length: 6 }, async (_, i) => (await users[i % 2]!.get(i % 4 < 2 ? '/dashboard' : '/operations')).text()))
    pages.forEach((html, i) => {
      expect(html).toContain(PLACES[i % 2])
      expect(html).not.toContain(PLACES[1 - (i % 2)])
    })
    await new Promise((resolve) => setTimeout(resolve, 3000))
  }
})

test('NEO-05 받은 파일과 머리글에 비밀값이 없고, 로그인하지 않으면 볼 수 없다', async ({ page, request }) => {
  const bodies: Promise<string>[] = []
  page.on('requestfinished', (r) => bodies.push(r.response().then(async (a) => JSON.stringify(a?.headers()) + (await a?.text().catch(() => '')))))
  await login(page, '가온대학교 대학 관리자')
  await open(page, '/operations')
  await page.waitForLoadState('networkidle')
  const received = (await Promise.all(bodies)).join()
  expect(received).toContain('격리 사유')
  for (const secret of ['postgresql://', 'app_user', 'neon.tech', 'DATABASE_URL', 'SESSION_SECRET', 'session_lookup']) expect(received.includes(secret), secret).toBe(false)
  for (const path of ['/dashboard', '/operations']) {
    const answer = await request.get(path, { maxRedirects: 0 })
    expect([answer.status(), answer.headers().location]).toEqual([307, '/login'])
  }
  const cookies = await page.context().cookies()
  expect(cookies.find((c) => c.name === 'session')).toMatchObject({ httpOnly: true, secure: true, sameSite: 'Lax' })
})
