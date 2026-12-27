import { readFileSync } from 'node:fs'
import { createServer } from 'node:http'
import type { AddressInfo } from 'node:net'
import type { APIRequestContext, Page } from '@playwright/test'
import { type Account, CAREER, cookie, expect, fresh, GAON, login, NURI, PLATFORM, REAL_ADMIN, REAL_PLATFORM, sql, table, test } from './help'
import { idp } from './idp'
import { CLOSED } from '../playwright.config'

/** 시스템 관리 화면 (ROL-08, ROL-10~14). 게시 전 대학교(8번)와 플랫폼의 실제 관리자로 바꾸고, DB를 바로 읽어 비교한다 */
const SELF = 'http://localhost:3101'
const manifest = Object.entries<any>(JSON.parse(readFileSync('.next/server/server-reference-manifest.json', 'utf8')).node)

/** 양식을 거치지 않고 저장 기능을 바로 부른다. 화면에 단추가 없는 사람도 이렇게는 부를 수 있다 */
function packed(fields: Record<string, string>): FormData {
  const form = new FormData()
  for (const [name, value] of Object.entries(fields)) form.append(`_1_${name}`, value)
  form.append('0', '[null,"$K1"]') // 앞에 온 값만 양식으로 읽으므로 마지막에 둔다
  return form
}
async function invoke(request: APIRequestContext, account: Account | null, name: string, fields: Record<string, string>, origin = SELF, server = SELF) {
  const [id] = manifest.find(([, a]) => a.exportedName === name) as [string, unknown]
  const answer = await request.post(`${server}/admin`, {
    headers: { 'next-action': id, origin, ...(account && { cookie: `session=${await login(account)}` }) },
    multipart: packed(fields),
    maxRedirects: 0,
  })
  const text = await answer.text()
  return { status: answer.status(), message: /"message":"([^"]*)"/.exec(text)?.[1] ?? null, to: answer.headers()['x-action-redirect'] ?? null }
}

const find = async (account: Account) => (await sql('select * from svc.user_account where issuer = $1 and subject = $2', [account.issuer, account.subject]))[0]
const history = (key: string | number) => sql(`select user_id, role, host(client_ip) as ip, action, before, after from svc.change_log where target_key = $1 order by change_id`, [String(key)])
const form = (page: Page, name: string) => page.getByRole('form', { name })
const DONE = '저장했습니다.'
const NOT_YOURS = '이 항목은 바꿀 수 없습니다.'

test('ROL-08 ROL-11 계정을 등록하고, 바꾸고, 중지하면 바로 적용되고 이력이 남는다', async ({ page, as, request }) => {
  const admin = await find(REAL_ADMIN)
  const made = { issuer: REAL_ADMIN.issuer, subject: `new-${Date.now()}` }
  await as(REAL_ADMIN, '/admin/accounts')
  const add = form(page, '새 계정 등록')
  await add.getByLabel('역할').selectOption('취업지원 담당자')
  await add.getByLabel('이름').fill('=<b>시험 담당자</b>')
  await add.getByLabel('사용자 식별값').fill(` ${made.subject} `)
  await add.getByRole('button').click()
  await expect(add.getByRole('status')).toHaveText(DONE)
  await expect(add.getByLabel('이름')).toHaveValue('') // 다음 사람을 적을 수 있게 비운다
  const id = (await find(made)).user_id
  expect(await find(made)).toMatchObject({ university_id: 8, role: 'CAREER_STAFF', is_active: true, person_key: null, display_name: '=<b>시험 담당자</b>' })

  // 같은 식별값은 다시 등록할 수 없고, 적은 값은 남는다
  await add.getByLabel('역할').selectOption('사업단 담당자')
  await add.getByLabel('이름').fill('다른 이름')
  await add.getByLabel('사용자 식별값').fill(made.subject)
  await add.getByRole('button').click()
  await expect(add.getByRole('status')).toHaveText('이미 등록되어 있습니다.')
  await expect(add.getByLabel('이름')).toHaveValue('다른 이름')
  await expect(add.getByLabel('사용자 식별값')).toHaveValue(made.subject)

  // 새 계정으로 로그인해 둔다
  const session = await login(made)
  const seen = async (path: string) => (await request.get(`${SELF}${path}`, { headers: { cookie: `session=${session}` }, maxRedirects: 0 })).text()
  expect(await seen('/admin/accounts')).toContain('이 화면은 대학 관리자와 플랫폼 관리자만')

  await page.getByRole('link', { name: '=<b>시험 담당자</b>' }).click()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('=<b>시험 담당자</b>')
  await form(page, '이름 바꾸기').getByLabel('이름').fill('새 담당자')
  await form(page, '이름 바꾸기').getByRole('button').click()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('새 담당자')
  await form(page, '역할 바꾸기').getByLabel('역할').selectOption('대학 관리자')
  await form(page, '역할 바꾸기').getByRole('button').click()
  await expect(form(page, '역할 바꾸기').getByRole('status')).toHaveText(DONE)
  expect(await seen('/admin/accounts')).toContain('새 계정 등록') // 다시 로그인하지 않아도 바뀐 역할이 적용된다
  await page.getByRole('button', { name: '사용 중지' }).click()
  await expect(page.getByRole('button', { name: '다시 사용' })).toBeVisible()
  expect(await sql('select 1 from svc.login_session where user_id = $1', [id])).toEqual([])
  await page.getByRole('button', { name: '다시 사용' }).click()
  await expect(page.getByRole('button', { name: '사용 중지' })).toBeVisible()
  expect((await request.get(`${SELF}/admin/accounts`, { headers: { cookie: `session=${session}` }, maxRedirects: 0 })).headers().location).toBe('/login') // 예전 쿠키는 되살아나지 않는다

  const by = { user_id: admin.user_id, role: 'UNIV_ADMIN' }
  const log = await history(id)
  expect(log).toMatchObject([
    { ...by, action: 'INSERT', before: null, after: { user_id: id, university_id: 8, issuer: made.issuer, subject: made.subject, role: 'CAREER_STAFF', is_active: true, display_name: '=<b>시험 담당자</b>' } },
    { ...by, action: 'UPDATE', before: { display_name: '=<b>시험 담당자</b>' }, after: { display_name: '새 담당자' } },
    { ...by, action: 'UPDATE', before: { role: 'CAREER_STAFF' }, after: { role: 'UNIV_ADMIN' } },
    { ...by, action: 'UPDATE', before: { is_active: true }, after: { is_active: false } },
    { ...by, action: 'UPDATE', before: { is_active: false }, after: { is_active: true } },
  ])
  expect(log.every((l) => /^(127\.0\.0\.1|::1)$/.test(l.ip))).toBe(true)
  // 화면의 이력은 새것부터. 계정 화면과 전체 이력이 같다
  const shown = (await table(page, '이 계정의 변경 이력 표')).slice(1).map((r) => [r[1], r[4], r[5]])
  const who = `${admin.display_name} (대학 관리자)`
  expect(shown.slice(0, 4)).toEqual([[who, '변경', '상태: 중지됨 → 사용 중'], [who, '변경', '상태: 사용 중 → 중지됨'], [who, '변경', '역할: 취업지원 담당자 → 대학 관리자'], [who, '변경', '이름: =<b>시험 담당자</b> → 새 담당자']])
  expect(shown).toHaveLength(5)
  await page.goto('/admin/changes')
  const all = (await table(page, '변경 이력 표')).slice(1)
  expect(all.filter((r) => r[3]!.startsWith(`계정 ${id} `)).map((r) => [r[1], r[4], r[5]])).toEqual(shown)
})

test('자신의 계정, 다른 대학의 계정, 학생의 역할은 바꿀 수 없다', async ({ page, as, request }) => {
  const own = await find(REAL_ADMIN)
  const [gaon, student, professor, operator] = await Promise.all([find(CAREER), find({ ...REAL_ADMIN, subject: 'STUDENT' }), find({ ...REAL_ADMIN, subject: 'PROFESSOR' }), find({ ...REAL_PLATFORM, subject: 'DATA_OPERATOR' })])
  await as(REAL_ADMIN, `/admin/accounts/${own.user_id}`)
  await expect(page.locator('.empty').first()).toHaveText('자신의 계정은 바꿀 수 없습니다. 다른 관리자에게 요청하세요.')
  await expect(page.locator('main form')).toHaveCount(0)
  for (const id of [gaon.user_id, operator.user_id, 0, '01', 'x', 99999999999]) expect((await page.goto(`/admin/accounts/${id}`))!.status(), String(id)).toBe(404)
  await page.goto(`/admin/accounts/${student.user_id}`)
  await expect(page.locator('main form')).toHaveCount(2) // 이름과 사용 중지만
  for (const target of [own, gaon, operator]) {
    expect((await invoke(request, REAL_ADMIN, 'renameAccount', { id: String(target.user_id), name: '바뀜' })).message).toBe(NOT_YOURS)
    expect((await invoke(request, REAL_ADMIN, 'changeRole', { id: String(target.user_id), role: 'PROJECT_STAFF' })).message).toBe(NOT_YOURS)
    expect((await invoke(request, REAL_ADMIN, 'setActive', { id: String(target.user_id), active: 'false' })).message).toBe(NOT_YOURS)
  }
  for (const target of [student, professor]) expect((await invoke(request, REAL_ADMIN, 'changeRole', { id: String(target.user_id), role: 'UNIV_ADMIN' })).message).toBe(NOT_YOURS)
  for (const role of ['PLATFORM_ADMIN', 'DATA_OPERATOR', 'STUDENT', 'NOBODY', '']) {
    expect((await invoke(request, REAL_ADMIN, 'addAccount', { name: '이름', subject: `bad-${role}`, role })).message).toBe('역할을 고르세요.')
    expect((await invoke(request, REAL_ADMIN, 'changeRole', { id: String(own.user_id), role })).message).toBe('역할을 고르세요.')
  }
  expect(await Promise.all([own, gaon, student, professor, operator].map((a) => find(a)))).toEqual([own, gaon, student, professor, operator])
  // 발급자를 적어 보내도 자기 대학에만 만든다
  const sent = `forged-${Date.now()}`
  await invoke(request, REAL_ADMIN, 'addAccount', { name: '이름', subject: sent, role: 'CAREER_STAFF', issuer: 'demo:GAON', university: '1', university_id: '1' })
  expect(await sql('select university_id, issuer from svc.user_account where subject = $1', [sent])).toEqual([{ university_id: 8, issuer: REAL_ADMIN.issuer }])
})

/** 저장 기능과, 체험 계정이 아닌 사람 가운데 쓸 수 있는 역할 */
const COMMANDS: Record<string, { fields: Record<string, string>; roles: string[] }> = {
  addUniversity: { fields: { id: '66', code: 'DENIED', name: '시험 거부', sido: 'KR-11' }, roles: ['PLATFORM_ADMIN'] },
  editUniversity: { fields: { id: '9', name: '시험 거부', sido: 'KR-11' }, roles: ['PLATFORM_ADMIN'] },
  addIssuer: { fields: { university: '9', issuer: 'ISSUER', client: 'web' }, roles: ['PLATFORM_ADMIN'] },
  editIssuer: { fields: { id: 'https://idp.example/empty', issuer: 'ISSUER', client: 'denied' }, roles: ['PLATFORM_ADMIN'] },
  addAccount: { fields: { name: '시험 거부', subject: 'denied', role: 'CAREER_STAFF', issuer: 'https://idp.example/empty' }, roles: ['UNIV_ADMIN', 'PLATFORM_ADMIN'] },
  renameAccount: { fields: { id: 'ID', name: '시험 거부' }, roles: ['UNIV_ADMIN'] },
  changeRole: { fields: { id: 'ID', role: 'UNIV_ADMIN' }, roles: ['UNIV_ADMIN'] },
  setActive: { fields: { id: 'ID', active: 'false' }, roles: ['UNIV_ADMIN'] },
}

test('ROL-10 ROL-03 저장 기능은 정한 역할만 쓸 수 있고, 체험 계정은 볼 수만 있다', async ({ request, page, as }) => {
  test.slow()
  const kept = await fresh({ ...REAL_ADMIN, subject: 'PROJECT_STAFF' })
  let asked = 0 // 로그인 서버인 척하는 곳. 권한이 없는 사람의 요청으로는 접속하지 않아야 한다
  const server = createServer((_, response) => { asked++; response.writeHead(500).end() })
  await new Promise<void>((done) => server.listen(0, '127.0.0.1', done))
  const issuer = `http://127.0.0.1:${(server.address() as AddressInfo).port}`
  expect(manifest.map(([, a]) => a.exportedName).filter((n) => !['askAi', 'demoLogin', 'logout', 'search', 'searchAccounts', 'submitIndustry'].includes(n)).sort()).toEqual(Object.keys(COMMANDS).sort())
  const state = () => sql(`select (select jsonb_agg(u order by user_id) from svc.user_account u where user_id = $1 or display_name = '시험 거부') as accounts,
    (select jsonb_agg(s order by issuer) from svc.sso_config s where issuer like 'https://idp.example/%') as issuers, (select jsonb_agg(u) from svc.university u where university_id in (9, 66)) as universities`, [kept.id])
  const before = await state()
  const real = ['STUDENT', 'PROFESSOR', 'CAREER_STAFF', 'PROJECT_STAFF', 'UNIV_ADMIN', 'PLATFORM_ADMIN', 'DATA_OPERATOR'].map((role) => [role, { issuer: ['PLATFORM_ADMIN', 'DATA_OPERATOR'].includes(role) ? REAL_PLATFORM.issuer : REAL_ADMIN.issuer, subject: role }] as const)
  for (const [name, { fields, roles }] of Object.entries(COMMANDS)) {
    const sent = Object.fromEntries(Object.entries(fields).map(([k, v]) => [k, v.replace('ID', String(kept.id)).replace('ISSUER', issuer)]))
    for (const [role, account] of real) if (!roles.includes(role)) expect((await invoke(request, account, name, sent)).message, `${name} ${role}`).toMatch(/바꿀 수 없습니다|역할을 고르세요/)
    for (const account of [GAON, NURI, PLATFORM, CAREER]) expect((await invoke(request, account, name, sent)).message, `${name} ${account.issuer}`).toBe('체험 계정으로는 볼 수만 있습니다.')
    expect((await invoke(request, null, name, sent)).to, name).toContain('/login')
    const [, own] = real.find(([role]) => role === roles[0])!
    expect((await invoke(request, own, name, sent, 'https://other.example')).status, `${name} 다른 사이트`).toBe(500) // ROL-07
  }
  expect(await state()).toEqual(before)
  expect(asked).toBe(0)
  expect((await invoke(request, REAL_PLATFORM, 'addIssuer', { ...COMMANDS.addIssuer!.fields, issuer })).message).toContain('로그인 서버에서 설정을 읽지 못했습니다')
  expect(asked).toBeGreaterThan(0)
  await new Promise((done) => server.close(done).closeAllConnections())
  // 체험 계정의 화면에서는 단추가 모두 꺼져 있다. 찾기만 된다
  for (const [account, path] of [[PLATFORM, '/admin/universities'], [PLATFORM, '/admin/sso'], [PLATFORM, '/admin/accounts'], [GAON, '/admin/accounts'], [GAON, `/admin/accounts/${(await find(CAREER)).user_id}`]] as const) {
    await as(account, path)
    await expect(page.locator('.alert')).toContainText('체험 계정으로는 볼 수만 있습니다')
    const buttons = page.locator('main form:not([role=search]) button')
    expect(await buttons.count(), path).toBeGreaterThan(0)
    for (const button of await buttons.all()) await expect(button).toBeDisabled()
  }
})

test('플랫폼 관리자가 등록한 대학의 첫 관리자가 그 대학의 로그인 서버로 로그인한다', async ({ page, as, browser, request }) => {
  const server = await idp()
  const id = 100 + (Date.now() % 9000)
  const name = `시험 대학교 ${id}`
  const cleanup = async () => {
    await sql('delete from svc.user_account where university_id = $1', [id])
    await sql('delete from svc.sso_config where university_id = $1', [id])
    await sql('delete from svc.university where university_id = $1', [id])
    await server.close()
  }
  try {
    // 대학
    await as(REAL_PLATFORM, '/admin')
    await expect(page).toHaveURL('/admin/universities')
    const university = form(page, '새 대학 등록')
    const fill = async (number: string, code: string) => {
      await university.getByLabel('번호').fill(number)
      await university.getByLabel('코드').fill(code)
      await university.getByLabel('이름').fill(name)
      await university.getByLabel('지역').selectOption('부산')
      await university.getByRole('button').click()
    }
    await fill('1', `T${id}`)
    await expect(university.getByRole('status')).toHaveText('이미 등록되어 있습니다.')
    await fill(String(id), `T${id}`)
    await expect(university.getByRole('status')).toHaveText(DONE)
    await page.getByText(`${name} 바꾸기`).click()
    await form(page, `${name} 바꾸기`).getByLabel('지역').selectOption('서울')
    await form(page, `${name} 바꾸기`).getByRole('button').click()
    await expect.poll(async () => (await table(page, '등록한 대학 표')).find((r) => r[2] === name)).toEqual([String(id), `T${id}`, name, '서울', '없음'])

    // SSO 설정. 주소가 틀리거나, 답하지 않거나, 스스로 밝힌 발급자가 다르면 등록하지 않는다
    await page.getByRole('navigation', { name: '시스템 관리' }).getByRole('link', { name: 'SSO 설정' }).click()
    const sso = form(page, '새 로그인 서버 등록')
    const register = async (issuer: string) => {
      await sso.getByLabel('소속').selectOption(name)
      await sso.getByLabel('발급자').fill(issuer)
      await sso.getByLabel('클라이언트 ID').fill('campus-web')
      await sso.getByRole('button').click()
    }
    for (const issuer of ['http://idp.example/x', 'https://user:pw@idp.example', 'https://idp.example/?a=1', 'https://idp.example/#a', 'ftp://idp.example']) {
      await register(issuer)
      await expect(sso.getByRole('status'), issuer).toHaveText('발급자는 https://로 시작하는 주소입니다. 물음표 뒤는 적지 않습니다.')
    }
    // 화면이 이 PC의 주소로 열리지 않은 서버에서는 이 PC의 로그인 서버도 http로 등록할 수 없다
    const closed = `http://localhost:${CLOSED}`
    expect(await invoke(request, REAL_PLATFORM, 'addIssuer', { university: String(id), issuer: server.issuer, client: 'campus-web' }, closed, closed)).toMatchObject({ message: '발급자는 https://로 시작하는 주소입니다. 물음표 뒤는 적지 않습니다.' })
    await register(server.issuer.replace(/127\.0\.0\.1|localhost/, (h) => (h === 'localhost' ? '127.0.0.1' : 'localhost')))
    await expect(sso.getByRole('status')).toContainText('로그인 서버에서 설정을 읽지 못했습니다')
    for (const issuer of [`${server.issuer}/`, `${server.issuer}/.well-known/openid-configuration`]) {
      await sso.getByLabel('클라이언트 ID').fill('')
      await register(issuer)
      await expect(sso.getByRole('status'), issuer).toContainText('로그인 서버에서 설정을 읽지 못했습니다')
      expect(await sql('select issuer from svc.sso_config where university_id = $1', [id]), issuer).toEqual([])
    }
    await register(server.issuer)
    await expect(sso.getByRole('status')).toHaveText(DONE)
    expect(await sql('select issuer, client_id from svc.sso_config where university_id = $1', [id])).toEqual([{ issuer: server.issuer, client_id: 'campus-web' }])

    // 첫 대학 관리자. 역할은 로그인 서버의 소속이 정한다
    await page.getByRole('navigation', { name: '시스템 관리' }).getByRole('link', { name: '계정' }).click()
    const add = form(page, '새 계정 등록')
    await add.getByLabel('소속과 로그인 서버').selectOption(`${name} 대학 관리자 (${server.issuer})`)
    await add.getByLabel('이름').fill('첫 관리자')
    await add.getByLabel('사용자 식별값').fill('someone')
    await add.getByRole('button').click()
    await expect(add.getByRole('status')).toHaveText(DONE)
    const visitor = await (await browser.newContext({ baseURL: SELF, locale: 'ko-KR' })).newPage()
    await visitor.goto('/login')
    await visitor.getByRole('link', { name }).click()
    await expect(visitor.locator('.account')).toContainText(`${name} 대학 관리자`)
    await visitor.goto('/admin/changes')
    const by = `계정 ${(await find(REAL_PLATFORM)).user_id} (플랫폼 관리자)` // 다른 소속의 관리자는 이름 대신 번호로 보인다
    expect((await table(visitor, '변경 이력 표')).slice(1).map((r) => [r[1], r[4]])).toEqual(['등록', '등록', '변경', '등록'].map((action) => [by, action]))
    await visitor.context().close()

    // 계정이 생기면 발급자는 바꿀 수 없고 클라이언트 ID는 바꿀 수 있다
    const other = await idp()
    await page.goto('/admin/sso')
    await page.locator('summary', { hasText: server.issuer }).click()
    const edit = form(page, `${server.issuer} 바꾸기`)
    await edit.getByLabel('발급자').fill(other.issuer)
    await edit.getByRole('button').click()
    await expect(edit.getByRole('status')).toHaveText('이 설정을 쓰는 계정이 있어 바꿀 수 없습니다.')
    await edit.getByLabel('발급자').fill(server.issuer)
    await edit.getByLabel('클라이언트 ID').fill('new-web')
    await edit.getByRole('button').click()
    await expect(edit.getByRole('status')).toHaveText(DONE)
    expect((await history(server.issuer)).at(-1)).toMatchObject({ action: 'UPDATE', before: { client_id: 'campus-web' }, after: { client_id: 'new-web' } })
    await other.close()
  } finally {
    await cleanup()
  }
})

test('ROL-12 열람 기록은 한 번에 본 것을 한 줄로 묶고, 기간·역할·학생으로 찾는다', async ({ page, as }) => {
  const user = await fresh({ ...REAL_ADMIN, subject: 'CAREER_STAFF' })
  const other = await fresh(CAREER) // 가온대
  const key = (n: number) => `00000000-0000-4000-8000-${String(user.id * 1000 + n).padStart(12, '0')}`
  const add = (at: string, keys: string[], resource: string, role = 'CAREER_STAFF', university = 8, id = user.id) =>
    sql(`insert into svc.access_log (accessed_at, university_id, user_id, role, student_key, resource, client_ip) select $1, $2, $3, $4, k, $5, '192.0.2.9' from unnest($6::uuid[]) k`, [at, university, id, role, resource, keys])
  await add('2026-01-05 00:00:00+09', [key(1)], 'STUDENT_DETAIL')
  await add('2026-01-05 23:59:59.999+09', [key(1), key(2), key(3)], 'STUDENT_DOWNLOAD')
  await add('2026-01-06 00:00:00+09', [key(2)], 'STUDENT_DETAIL')
  await add('2026-01-04 23:59:59+09', [key(4)], 'STUDENT_DETAIL', 'STUDENT')
  await add('2026-01-05 12:00:00+09', [key(5)], 'STUDENT_DETAIL', 'CAREER_STAFF', 1, other.id)
  const name = user.subject.slice(0, 12)
  const read = async (query: string) => {
    await page.goto(`/admin/access?${query}`)
    return (await table(page, '열람 기록 표')).slice(1)
  }
  await as(REAL_ADMIN, '/admin/access')
  const first = ['2026. 1. 5. 00:00:00', name, '취업지원 담당자', '상세 열람', key(1), '192.0.2.9']
  const bulk = ['2026. 1. 5. 23:59:59', name, '취업지원 담당자', '엑셀 내려받기', '3명', '192.0.2.9']
  const next = ['2026. 1. 6. 00:00:00', name, '취업지원 담당자', '상세 열람', key(2), '192.0.2.9']
  const before = ['2026. 1. 4. 23:59:59', name, '학생', '상세 열람', key(4), '192.0.2.9']
  expect(await read('from=2026-01-05&to=2026-01-05')).toEqual([bulk, first])
  expect(await read('from=2026-01-04&to=2026-01-06')).toEqual([next, bulk, first, before])
  expect(await read('from=2026-01-04&to=2026-01-06&role=STUDENT')).toEqual([before])
  expect(await read('from=2026-01-04&to=2026-01-06&resource=STUDENT_DOWNLOAD')).toEqual([bulk])
  expect(await read(`from=2026-01-04&to=2026-01-06&student=${key(2)}`)).toEqual([next, bulk]) // 내려받기에 들어 있던 것도 찾는다
  expect(await read(`from=2026-01-04&to=2026-01-06&student=${key(5)}`)).toEqual([]) // 다른 대학
  for (const [student, text] of [["x' or 1=1", '가명 키의 모양이 아닙니다.'], [key(9), '조건에 맞는 기록이 없습니다.']]) {
    await page.goto(`/admin/access?from=2026-01-04&to=2026-01-06&student=${encodeURIComponent(student as string)}`)
    await expect(page.locator('.empty')).toHaveText(text as string)
  }
  // 틀린 날짜는 최근 30일로 본다
  for (const from of ['2026-02-30', 'x', '99999-01-01']) expect((await page.goto(`/admin/access?from=${from}&to=${from}`))!.status()).toBe(200)
  // 쪽을 넘겨도 조건이 그대로고 빠지는 것이 없다
  for (let i = 0; i < 60; i++) await add(`2026-02-01 10:${String(i).padStart(2, '0')}:00+09`, [key(10 + i)], 'STUDENT_DETAIL')
  const one = await read('from=2026-02-01&to=2026-02-01&role=CAREER_STAFF')
  await page.getByRole('link', { name: '다음' }).click()
  await expect(page).toHaveURL(/page=2/)
  await expect(page.getByRole('link', { name: '다음' })).toHaveCount(0)
  const two = (await table(page, '열람 기록 표')).slice(1)
  expect([one.length, two.length]).toEqual([50, 10])
  expect([...one, ...two].map((r) => r[4])).toEqual(Array.from({ length: 60 }, (_, i) => key(69 - i)))
})

test('ROL-13 접속 주소는 바로 앞의 프록시가 적은 것만 남기고, 체험 계정의 것은 남기지 않는다', async ({ request }) => {
  const target = await fresh({ ...REAL_ADMIN, subject: 'CAREER_STAFF' })
  const [id] = manifest.find(([, a]) => a.exportedName === 'renameAccount') as [string, unknown]
  const seen = async (forwarded: string) => {
    await request.post(`${SELF}/admin`, { headers: { 'next-action': id, origin: SELF, 'x-forwarded-for': forwarded, cookie: `session=${await login(REAL_ADMIN)}` }, multipart: packed({ id: String(target.id), name: `이름 ${forwarded}` }) })
    return (await history(target.id)).at(-1).ip
  }
  expect(await seen('198.51.100.1, 203.0.113.5')).toBe('203.0.113.5') // 앞의 것은 접속한 사람이 꾸밀 수 있다
  expect(await seen('2001:db8::1')).toBe('2001:db8::1')
  expect(await seen('::ffff:203.0.113.9')).toBe('203.0.113.9')
  expect(await seen(`' or 1=1`)).toBeNull()
  const user = await fresh(CAREER)
  const [student] = await sql(`select s.student_key from svc.student_scope s join svc.published_state on active_slot = slot where university_id = 1 and career_scope limit 1`)
  expect((await request.get(`${SELF}/students/${student.student_key}`, { headers: { 'x-forwarded-for': '203.0.113.5', cookie: `session=${await login(user)}` } })).status()).toBe(200)
  expect(await sql('select client_ip from svc.access_log where user_id = $1', [user.id])).toEqual([{ client_ip: null }])
})

test('계정은 이름과 식별값, 역할, 상태로 찾고, 찾은 이름은 주소에 남지 않는다', async ({ page, as, context }) => {
  const admin = await fresh(REAL_ADMIN)
  await sql(`insert into svc.user_account (university_id, issuer, subject, role, display_name, is_active) select 8, $1, 'find-' || n, case when n % 2 = 0 then 'CAREER_STAFF' else 'PROJECT_STAFF' end, '찾을 사람 ' || n, n % 3 > 0 from generate_series(1, 120) n on conflict do nothing`, [REAL_ADMIN.issuer])
  await as(admin, '/admin/accounts')
  const search = page.getByRole('search')
  const go = async (q: string, role: string, state: string) => {
    await search.getByLabel('이름 또는 식별값').fill(q)
    await search.getByLabel('역할').selectOption(role)
    await search.getByLabel('상태').selectOption(state)
    const answer = page.waitForResponse((r) => r.request().method() === 'POST')
    await search.getByRole('button').click()
    await answer
    const params = new URLSearchParams({ ...(role && { role }), ...(state && { state }) }).toString()
    await expect(page).toHaveURL(`/admin/accounts${params && `?${params}`}`)
    await page.waitForLoadState('networkidle')
    const rows: string[][] = []
    for (;;) {
      rows.push(...(await table(page, '계정 목록 표')).slice(1))
      const more = page.getByRole('link', { name: '다음' })
      if (!(await more.count())) return rows
      const [now] = [page.url()]
      await more.click()
      await expect(page).not.toHaveURL(now)
      await page.waitForLoadState('networkidle')
    }
  }
  const want = (test: (n: number) => boolean) => Array.from({ length: 120 }, (_, i) => i + 1).filter(test).map((n) => `find-${n}`).sort()
  const names = (rows: string[][]) => rows.map((r) => r[2]!).sort()
  expect(names(await go('찾을 사람', '', ''))).toEqual(want(() => true))
  expect(names(await go('찾을 사람', 'CAREER_STAFF', ''))).toEqual(want((n) => n % 2 === 0))
  expect(names(await go('찾을 사람', 'CAREER_STAFF', 'stopped'))).toEqual(want((n) => n % 6 === 0))
  expect(names(await go('find-11', '', ''))).toEqual(want((n) => String(n).startsWith('11')))
  expect(await go('%', '', '')).toEqual([])
  const saved = async () => (await context.cookies(`${SELF}/admin/accounts`)).find((c) => c.name === 'account-search')
  expect(await saved()).toMatchObject({ httpOnly: true, secure: true, path: '/admin/accounts' })
  await page.getByRole('button', { name: '로그아웃' }).click()
  await expect(page).toHaveURL('/login')
  expect(await saved()).toBeUndefined()
})

test('ROL-14 DB가 거부하면 저장하지 않은 것을 알리고, 오류의 내용은 남기지 않는다', async ({ request }) => {
  const secret = `secret-${Date.now()}`
  await invoke(request, REAL_ADMIN, 'addAccount', { name: '이름', subject: secret, role: 'CAREER_STAFF' })
  expect((await invoke(request, REAL_ADMIN, 'addAccount', { name: '이름', subject: secret, role: 'CAREER_STAFF' })).message).toBe('이미 등록되어 있습니다.')
  for (const fields of [{ name: '', subject: 'x' }, { name: 'x', subject: '' }, { name: '가'.repeat(51), subject: 'x' }, { name: 'a\nb', subject: 'x' }, { name: 'x', subject: 'a\u200bb' }, { name: 'x', subject: 'x'.repeat(256) }] as Record<string, string>[])
    expect((await invoke(request, REAL_ADMIN, 'addAccount', { ...fields, role: 'CAREER_STAFF' })).message, JSON.stringify(fields)).toBe('이름과 사용자 식별값을 확인하세요.')
  for (const [fields, message] of [[{ id: '0' }, '번호'], [{ id: '10000' }, '번호'], [{ id: '1e3' }, '번호'], [{ code: 'a' }, '코드'], [{ code: 'A;B' }, '코드'], [{ sido: 'KR-99' }, '지역'], [{ name: ' ' }, '이름']] as const)
    expect((await invoke(request, REAL_PLATFORM, 'addUniversity', { id: '77', code: 'BAD77', name: '시험 77', sido: 'KR-11', ...fields })).message, JSON.stringify(fields)).toContain(message)
  expect(await sql('select 1 from svc.university where university_id = 77')).toEqual([])
  expect(readFileSync(process.env.SERVER_LOG as string, 'utf8')).not.toContain(secret)
})
