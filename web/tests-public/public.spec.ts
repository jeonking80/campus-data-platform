import { readFileSync } from 'node:fs'
import { type APIRequestContext, type Browser, expect, type Page, test } from '@playwright/test'
import { LOCAL } from '../public.config'

const PLACES = ['가온대학교', '누리대학교']
const STAFF = ['대학 관리자', '취업지원 담당자', '사업단 담당자', '교수']
const ACCOUNTS = [...PLACES.flatMap((p) => STAFF.map((s) => `${p} ${s}`)), '플랫폼 플랫폼 관리자', '플랫폼 데이터 운영자']

/** 공개 주소는 사람이 보는 속도로 연다. 막혔으면 화면의 차이로 보지 않고 바로 알린다 */
async function open(page: Page, url: string) {
  if (!url.startsWith(LOCAL)) await page.waitForTimeout(2000)
  const answer = await page.goto(url)
  if (answer?.headers()['x-vercel-mitigated']) throw new Error('Vercel이 자동 접속으로 보고 막았습니다. 몇 분 뒤에 다시 실행하세요')
}

async function login(page: Page, name: string, base = '') {
  await open(page, `${base}/login`)
  // 오류 화면은 서버가 실패해도, 요청이 도중에 끊겨도 나온다. 어느 쪽인지 알 수 있게 실패한 요청을 적는다
  const failed: string[] = []
  page.on('requestfailed', (r) => failed.push(`${r.method()} ${r.url()} 끊김: ${r.failure()?.errorText}`))
  page.on('response', (r) => r.status() >= 400 && failed.push(`${r.request().method()} ${r.url()} ${r.status()} ${r.headers()['x-vercel-mitigated'] ?? ''} ${r.headers()['x-vercel-id'] ?? ''}`))
  await page.getByRole('button', { name, exact: true }).click()
  const broken = page.getByRole('heading', { name: '화면을 불러오지 못했습니다' })
  const arrived = page.waitForURL(name.endsWith(' 학생') ? /students\/.+/ : /dashboard|operations|admin/).then(() => null)
  const problem = await Promise.race([arrived, broken.waitFor().then(() => new Date().toISOString(), () => null)])
  if (problem) throw new Error(`${problem} 로그인하지 못함\n${failed.join('\n')}`)
}

/** 메뉴와 고르는 칸을 따라 볼 수 있는 화면을 모두 열고, 주소마다 화면의 글자를 모은다 */
async function read(page: Page) {
  const seen = new Map<string, string>()
  const next = [new URL(page.url()).pathname]
  for (let path = next.shift(); path; path = next.shift()) {
    // 학생은 아래에서 몇 명만 본다. 관리 화면은 로컬에만 SSO 계정과 그 이력이 있어 아래에서 따로 본다
    if (seen.has(path) || path.startsWith('/students') || path.startsWith('/admin')) continue
    // 지표의 근거는 지표마다 한 번만 연다. 연도별 값은 그 화면의 표에 모두 있다
    const metric = /^\/industry\/\w+/.exec(path)?.[0]
    if (metric && [...seen.keys()].some((p) => p.startsWith(`${metric}?`))) continue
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
    if (/관리자|사업단/.test(name)) expect(Object.keys(shown).filter((p) => p.startsWith('/industry/')).length).toBeGreaterThanOrEqual(12)
    expect(PLACES.filter((p) => text.includes(p))).toEqual(name.startsWith('플랫폼') ? PLACES : [name.split(' ')[0]])
    console.log(`${name}: 화면 ${Object.keys(shown).length}개`)
  })

/** 화면의 글자. 접어 둔 것도 편다 */
const text = async (page: Page) => {
  await page.locator('details').evaluateAll((all) => all.forEach((d) => ((d as HTMLDetailsElement).open = true)))
  return page.locator('main').innerText()
}

for (const [name, courses, scores] of [['가온대학교 취업지원 담당자', true, false], ['누리대학교 사업단 담당자', false, false], ['가온대학교 교수', true, true]] as const)
  test(`NEO-04 학생 목록과 상세, 내려받은 파일이 로컬과 같다: ${name}`, async ({ page, browser }) => {
    const local = await browser.newPage()
    await login(page, name)
    await login(local, name, LOCAL)
    const same = async (path: string) => {
      await open(page, new URL(path, page.url()).href)
      await open(local, LOCAL + path)
      const shown = await text(page)
      expect(shown, path).toBe(await text(local))
      return shown
    }
    for (const path of ['/students?status=GRADUATED', '/students?status=ENROLLED', '/students?page=2', '/students?page=9999', '/students']) await same(path)
    const links = await page.locator('tbody a').evaluateAll((all) => all.map((a) => (a as HTMLAnchorElement).pathname))
    const details = [links[0]!, links.at(-1)!]
    const shown: string[] = []
    for (const path of details) shown.push(await same(path))
    expect([shown.join().includes('교과목 이수'), shown.join().includes('등급')]).toEqual([courses, scores])
    await open(page, new URL('/students', page.url()).href)
    await open(local, `${LOCAL}/students`)
    const files = await Promise.all([page, local].map(async (p) => {
      const saved = p.waitForEvent('download')
      await p.getByRole('button', { name: '엑셀로 내려받기' }).click()
      return readFileSync(await (await saved).path())
    }))
    expect(files[0]!.length).toBeGreaterThan(5000)
    expect(files[0]!.equals(files[1]!)).toBe(true)
    // 다른 대학의 체험 계정으로는 같은 주소가 없는 화면이다
    const other = await (await browser.newContext()).newPage()
    await login(other, name.startsWith('가온') ? '누리대학교 취업지원 담당자' : '가온대학교 취업지원 담당자')
    await other.waitForTimeout(2000)
    expect((await other.goto(new URL(details[0]!, other.url()).href))?.status()).toBe(404)
  })

test('NEO-04 학생은 자기 정보만 본다', async ({ page, browser }) => {
  const local = await browser.newPage()
  await login(page, '누리대학교 학생')
  await login(local, '누리대학교 학생', LOCAL)
  expect(new URL(page.url()).pathname).toBe(new URL(local.url()).pathname)
  expect(await text(page)).toBe(await text(local))
  expect(await text(page)).toContain('example.invalid')
  await open(page, new URL('/students', page.url()).href)
  expect(page.url()).toBe(local.url().replace(LOCAL, new URL(page.url()).origin))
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

test('AI-07 공개 화면은 예시 답변임을 밝히고 보여준다', async ({ page }) => {
  await login(page, '누리대학교 사업단 담당자')
  await open(page, new URL('/ai', page.url()).href)
  await expect(page.locator('.alert')).toContainText('이 주소에는 AI가 연결되어 있지 않습니다.')
  await page.getByLabel('질문', { exact: true }).fill('올해 목표에 못 미친 사업 항목은?')
  await page.getByRole('button', { name: '묻기', exact: true }).click()
  const answer = page.getByRole('article', { name: '답변' })
  await expect(answer.locator('.tag')).toHaveText('예시 답변')
  await expect(answer.locator('.alert')).toContainText('숫자는 이 대학의 실적이 아닙니다')
  await page.getByRole('button', { name: '말로 묻기' }).click()
  await expect(page.getByRole('group', { name: '말로 묻기 전에' })).toContainText('말소리가 브라우저를 만든 회사의 서버로 보내질 수 있습니다.')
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
  for (const path of ['/dashboard', '/operations', '/students', '/ai', '/admin']) {
    const answer = await request.get(path, { maxRedirects: 0 })
    expect([answer.status(), answer.headers().location]).toEqual([307, '/login'])
  }
  const cookies = await page.context().cookies()
  expect(cookies.find((c) => c.name === 'session')).toMatchObject({ httpOnly: true, secure: true, sameSite: 'Lax' })
})
