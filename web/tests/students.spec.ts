import { execFileSync } from 'node:child_process'
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import type { APIRequestContext, Page } from '@playwright/test'
import { ROLES } from '@/lib/roles'
import { xlsx } from '@/lib/xlsx'
import { type Account, CAREER, cookie, expect, fresh, GAON, login, NURI, OPERATOR, PLATFORM, PROFESSOR, PROJECT, sql, STUDENT, table, test } from './help'

const SELF = 'http://localhost:3101'
const VIEWERS = { PROFESSOR, CAREER_STAFF: CAREER, PROJECT_STAFF: PROJECT }
const ACCOUNTS = { STUDENT, ...VIEWERS, UNIV_ADMIN: GAON, PLATFORM_ADMIN: PLATFORM, DATA_OPERATOR: OPERATOR }
const NAMES = Object.entries(ROLES).map(([code, name]) => [code, name.replace(' 담당자', '')] as const)

/** 역할마다 봐도 되는 학생. 정책이 쓰는 student_scope를 보지 않고 학적, 지도 배정, 실습에서 다시 구한다 */
const SCOPE = {
  STUDENT: `s.student_key = (select person_key from svc.user_account where issuer = 'demo:' || u.code and subject = 'STUDENT')`,
  PROFESSOR: `exists (select from svc.advisor_assignment a where a.slot = s.slot and a.student_key = s.student_key and a.ended_on is null
     and a.professor_key = (select person_key from svc.user_account where issuer = 'demo:' || u.code and subject = 'PROFESSOR'))`,
  CAREER_STAFF: `(s.status_code in ('GRADUATED', 'COMPLETED') or s.status_code = 'ENROLLED' and s.grade_level = 4)`,
  PROJECT_STAFF: `exists (select from svc.internship i where i.slot = s.slot and i.student_key = s.student_key)`,
}
type Viewer = keyof typeof SCOPE
const students = (role: Viewer | null, university = 1) =>
  sql(
    `select s.student_key as key, student_no as no, full_name as name, phone, email, s.department_key, status_code as status, d.name as department, admission_year::text as admitted, coalesce(graduated_on::text, '–') as graduated,
       case status_code when 'ENROLLED' then '재학' when 'GRADUATED' then '졸업' end as state, case when status_code = 'ENROLLED' then grade_level || '학년' else '–' end as grade
     from svc.student s join svc.published_state on active_slot = slot join svc.university u using (university_id) join svc.department d using (slot, university_id, department_key) join svc.student_pii using (slot, university_id, student_key)
     where s.university_id = $1 and ${role ? SCOPE[role] : 'true'} order by student_no`,
    [university],
  )
const line = (s: any) => [s.no, s.name, s.department, s.state, s.grade, s.admitted, s.graduated]
const HEAD = ['학번', '이름', '학과', '학적 상태', '학년', '입학연도', '졸업일']
const named = async (part: string) => (await students(null)).find((s) => s.name.includes(part))
const logs = (id: number) => sql('select university_id, role, student_key, resource from svc.access_log where user_id = $1 order by log_id', [id])
const as = async (request: APIRequestContext, account: Account | null, path: string, more: Parameters<APIRequestContext['fetch']>[1] = {}) =>
  request.fetch(`${SELF}${path}`, { maxRedirects: 0, ...more, headers: { ...(account && { cookie: `session=${await login(account)}` }), ...more.headers } })
const download = (request: APIRequestContext, account: Account | null, form: Record<string, string> = {}, headers: Record<string, string> = {}) => as(request, account, '/students/download', { method: 'POST', form, headers: { origin: SELF, ...headers } })

/** '찾기'를 누르고 답을 기다린다 */
const find = async (page: Page) => {
  const answer = page.waitForResponse((r) => r.request().method() === 'POST')
  await page.getByRole('button', { name: '찾기' }).click()
  await answer
}

/** 받은 파일을 다른 프로그램(openpyxl)으로 연다. [[값, 칸의 종류], ...] */
function open(file: Buffer): [string, string][][] {
  const path = join(mkdtempSync(join(tmpdir(), 'xlsx-')), 'a.xlsx')
  writeFileSync(path, file)
  const code = 'import json, sys, openpyxl; print(json.dumps([[[c.value, c.data_type] for c in r] for r in openpyxl.load_workbook(sys.argv[1]).active.iter_rows()]))'
  return JSON.parse(execFileSync(process.env.PYTHON as string, ['-c', code, path], { encoding: 'utf8' }))
}

/** 데이터 설계서 10장의 '역할별 조회 범위'. {데이터: {역할: 범위}} */
function documented(): Record<string, Record<string, string>> {
  const text = readFileSync('../docs/01_data-design.md', 'utf8').split('### 역할별 조회 범위')[1] as string
  const [head, , ...rows] = text.trim().split('\n\n')[0]!.split('\n').map((l) => l.split('|').slice(1, -1).map((c) => c.trim()))
  return Object.fromEntries(rows.map((r) => [r[0], Object.fromEntries(NAMES.map(([code, name]) => [code, r[head!.indexOf(name)] as string]))]))
}

// ── 주소 전체 ──

const LOGIN = '307 /login'
const SSO = '307 /login?error=sso'
const CLOSED = '200 이 화면은 대학 관리자와 플랫폼 관리자만'
const admin = (university: string, platform: string) => [LOGIN, ...Array(4).fill(CLOSED), university, platform, CLOSED]
const NONE = '404 없는 주소입니다'
const AI = '200 이 화면은 교수와 대학의 담당자만'
const INDUSTRY = '200 이 화면은 사업단 담당자와 대학 관리자만'
/** 주소마다 로그인하지 않은 사람, 학생, 교수, 취업지원, 사업단, 대학 관리자, 플랫폼 관리자, 데이터 운영자가 받는 답 */
const ROUTES: Record<string, string[]> = {
  '/': Array(8).fill('307 /dashboard'),
  '/health': Array(8).fill('200 ok'),
  '/login': Array(8).fill('200'),
  '/login/sso': Array(8).fill(SSO),
  '/login/callback': Array(8).fill(SSO),
  '/dashboard': [LOGIN, '307 /students', '200 취업률', '200 취업률', '200 취업률', '200 취업률', '307 /admin', '307 /operations'],
  '/industry': [LOGIN, ...Array(3).fill(INDUSTRY), '200 목표 대비 실적', '200 목표 대비 실적', INDUSTRY, INDUSTRY],
  '/industry/companies': [LOGIN, ...Array(3).fill(INDUSTRY), '200 수료 건수', '200 협약 만료', INDUSTRY, INDUSTRY],
  '/industry/upload': [LOGIN, ...Array(3).fill(INDUSTRY), '200 산학협력 실적 엑셀 (.xlsx', '200 파일은 사업단 담당자가 올립니다', INDUSTRY, INDUSTRY],
  '/industry/[metric]': [LOGIN, ...Array(3).fill(NONE), '200 이 값을 만든 원천', '200 이 값을 만든 원천', NONE, NONE],
  '/ai': [LOGIN, AI, ...Array(4).fill('200 질문하기'), AI, AI],
  '/operations': [LOGIN, ...Array(4).fill('200 이 화면은 대학 관리자와 데이터 운영자만'), '200 격리 사유', '200 이 화면은 대학 관리자와 데이터 운영자만', '200 격리 사유'],
  '/students': [LOGIN, '307 /students/KEY', ...Array(3).fill('200 엑셀로 내려받기'), ...Array(3).fill('200 이 화면은 교수, 취업지원 담당자, 사업단 담당자만')],
  '/students/[key]': [LOGIN, ...Array(4).fill('200 열람 기록에 남습니다'), ...Array(3).fill('404 없는 주소입니다')],
  '/admin': admin('307 /admin/accounts', '307 /admin/universities'),
  '/admin/universities': admin(NONE, '200 새 대학 등록'),
  '/admin/sso': admin(NONE, '200 새 로그인 서버 등록'),
  '/admin/accounts': admin('200 새 계정 등록', '200 새 계정 등록'),
  '/admin/accounts/[id]': admin('200 이 계정의 변경 이력', '200 이 계정의 변경 이력'),
  '/admin/access': admin('200 가명 키로 찾으면', NONE),
  '/admin/changes': admin('200 3년 동안 보관합니다', '200 3년 동안 보관합니다'),
  '/students/download': ['303 /login', '404', ...Array(3).fill('200'), ...Array(3).fill('404')],
}

test('ROL-03 모든 주소가 역할마다 정한 답을 하고, 볼 수 없는 학생은 어디에도 나오지 않는다', async ({ request }) => {
  test.slow()
  const built = Object.entries<string>(JSON.parse(readFileSync('.next/app-path-routes-manifest.json', 'utf8'))).map(([, path]) => path)
  expect(built.filter((p) => !p.startsWith('/_') && p !== '/icon.svg').sort()).toEqual(Object.keys(ROUTES).sort())
  const actions = Object.values<any>(JSON.parse(readFileSync('.next/server/server-reference-manifest.json', 'utf8')).node)
  expect(actions.map((a) => a.exportedName).sort()).toEqual(['addAccount', 'addIssuer', 'addUniversity', 'askAi', 'changeRole', 'demoLogin', 'editIssuer', 'editUniversity', 'logout', 'renameAccount', 'search', 'searchAccounts', 'setActive', 'submitIndustry'])
  const { key } = await named('<script>')
  const [{ user_id: id }] = await sql(`select user_id from svc.user_account where issuer = 'demo:GAON' and subject = 'UNIV_ADMIN'`)
  const everyone = [...(await students(null)), ...(await students(null, 2))]
  for (const [i, [role, account]] of [['없음', null] as const, ...Object.entries(ACCOUNTS)].entries()) {
    const visible = new Set(role in SCOPE ? (await students(role as Viewer)).map((s) => s.no) : [])
    for (const [route, answers] of Object.entries(ROUTES)) {
      const path = route.replace('[key]', key).replace('[id]', id).replace('[metric]', 'COMPANY_COUNT')
      const answer = route === '/students/download' ? await download(request, account, { status: 'GRADUATED' }) : await as(request, account, path)
      const [status, ...words] = (answers[i] as string).replace('KEY', key).split(' ')
      const text = await answer.text()
      const where = `${role} ${route}`
      expect(String(answer.status()), where).toBe(status)
      if (status?.startsWith('3')) expect(answer.headers().location, where).toBe(words[0])
      else if (words.length) expect(text, where).toContain(words.join(' '))
      const leaked = everyone.filter((s) => !visible.has(s.no) && (text.includes(s.no) || (text.includes(s.key) && !(role === 'UNIV_ADMIN' && route.startsWith('/admin'))))) // 관리 화면은 가명 키를 보여준다
       .map((s) => s.no)
      if (route !== '/students/[key]' || status === '200') expect(leaked, where).toEqual([])
      if (route === '/students/download') expect((await as(request, account, path)).status(), where).toBe(405)
    }
  }
})

for (const [role, account] of Object.entries(VIEWERS) as [Exclude<Viewer, 'STUDENT'>, Account][])
  test(`ROL-05 ${role}: 목록과 검색에 볼 수 있는 학생만 정해진 열로 나온다`, async ({ page, as }) => {
    const all = await students(role)
    expect(all.length).toBeGreaterThan(role === 'CAREER_STAFF' ? 100 : 10)
    await as(account, '/students')
    const read = async () => {
      const found: string[][] = []
      for (let at = 1; ; at++) {
        const [head, ...rows] = await table(page, '학생 목록 표')
        if (head) expect(head).toEqual(HEAD)
        found.push(...rows)
        const html = await (await page.request.get(page.url())).text()
        expect(html).not.toMatch(/example\.invalid|000-1234/) // 연락처는 화면 뒤의 데이터에도 없다
        const next = page.getByRole('link', { name: '다음' })
        if (!(await next.count())) return found
        await next.click()
        await expect(page.locator('#found')).toContainText(`가운데 ${at + 1}쪽`)
      }
    }
    await expect(page.locator('#found')).toContainText(`학생 ${all.length}명`)
    expect(await read()).toEqual(all.map(line))
    const cases = [
      ['1', '', '', (s: any) => s.name.includes('1')],
      [all[3].no, '', '', (s: any) => s === all[3]],
      ['NO-GAON-0003', '', '', (s: any) => s.no.startsWith('NO-GAON-0003')],
      ['O-GAON', '', '', () => false], // 학번은 앞에서부터 맞는 것만
      ['%', '', '', () => false], ['_', '', '', () => false], ["' or 1=1 --", '', '', () => false],
      ['  이름GAON3 ', '', '', (s: any) => s.name.includes('이름GAON3')],
      ['', '010', 'ENROLLED', (s: any) => s.department_key === '010' && s.status === 'ENROLLED'],
      ['', '', 'GRADUATED', (s: any) => s.status === 'GRADUATED'],
      ['', '', 'WITHDRAWN', () => false],
    ] as const
    for (const [q, department, status, keep] of cases) {
      await page.goto('/students')
      await page.getByLabel('이름 또는 학번').fill(q)
      await page.getByLabel('학과').selectOption(department)
      await page.getByLabel('학적 상태').selectOption(status)
      await find(page)
      const want = all.filter(keep)
      await expect(page.locator('#found'), `${q} ${department} ${status}`).toContainText(`학생 ${want.length}명`)
      await expect(page.getByLabel('이름 또는 학번')).toHaveValue(q.trim())
      await expect.poll(async () => (await table(page, '학생 목록 표')).slice(1), `${q} ${department} ${status}`).toEqual(want.slice(0, 50).map(line)) // 사람 수가 같은 앞의 결과를 읽지 않게 한다
      expect(await read(), `${q} ${department} ${status}`).toEqual(want.map(line))
    }
  })

test('ROL-05 없는 쪽이나 조건을 적어도 볼 수 있는 학생만 나온다', async ({ page, as }) => {
  const all = await students('CAREER_STAFF')
  const last = Math.ceil(all.length / 50)
  for (const [query, first] of [['page=0', 0], ['page=-3', 0], ['page=abc', 0], ['page=1.9', 0], [`page=${last}`, (last - 1) * 50], ['page=9999999999999', (last - 1) * 50], ['page=1&page=2', 0], ['department=zzz&status=zzz', 0]] as const) {
    await as(CAREER, `/students?${query}`)
    await expect(page.locator('#found')).toContainText(`학생 ${all.length}명`)
    expect((await table(page, '학생 목록 표'))[1], query).toEqual(line(all[first]))
  }
})

test('KPI-05 수식으로 시작하는 글자는 내려받은 엑셀에서도 글자다', () => {
  const risky = ['=1+1', '+1', '-1', '@SUM(1)']
  expect(open(xlsx('시험', [risky]))).toEqual([risky.map((v) => [v, 's'])])
})

test('ROL-05 내려받은 파일은 목록과 같은 행과 열이고, 받은 학생을 모두 기록한다', async ({ page, request }) => {
  for (const [role, name] of [['CAREER_STAFF', '취업지원'], ['PROFESSOR', '교수'], ['PROJECT_STAFF', '사업단']] as const) {
    const user = await fresh({ ...NURI, subject: role })
    const all = await students(role, 2)
    const answer = await download(request, user)
    expect(answer.headers()['content-disposition']).toBe('attachment; filename="students-2026-12-19.xlsx"')
    expect(answer.headers()['cache-control']).toContain('no-store')
    const rows = open(await answer.body())
    expect(rows.map((r) => r.map(([value]) => value)), name).toEqual([HEAD, ...all.map(line)])
    expect(rows.flat().filter(([, type]) => type !== 's')).toEqual([])
    const kept = (await logs(user.id)).map((l) => [l.university_id, l.role, l.resource, l.student_key])
    expect(kept.sort()).toEqual(all.map((s) => [2, role, 'STUDENT_DOWNLOAD', s.key]).sort())
    const some = open(await (await download(request, user, { status: 'GRADUATED', department: '050' })).body())
    expect(some.length - 1).toBe(all.filter((s) => s.status === 'GRADUATED' && s.department_key === '050').length)
  }
  // 게시하기 전의 대학에서 바로 요청하면 머리글만 있고, 파일 이름에 null이 들어가지 않는다
  await sql(`insert into svc.user_account (university_id, issuer, subject, role) values (8, 'demo:EMPTY', 'CAREER_STAFF', 'CAREER_STAFF') on conflict do nothing`)
  const empty = await download(request, { issuer: 'demo:EMPTY', subject: 'CAREER_STAFF' })
  expect([empty.headers()['content-disposition'], open(await empty.body()).length]).toEqual(['attachment; filename="students.xlsx"', 1])
  // 화면의 단추로도, 찾는 말과 함께 받는다. '='로 시작하는 이름은 수식이 되지 않는다
  await page.context().addCookies([cookie(await login(CAREER))])
  for (const [q, name] of [['=1', '=1+1'], ['script', `<script>window.hacked = 1</script>&"'`]] as const) {
    await page.goto('/students')
    await page.getByLabel('이름 또는 학번').fill(q)
    await find(page)
    await expect(page.locator('#found')).toContainText('학생 1명')
    await page.context().clearCookies({ name: 'student-search' }) // 다른 탭에서 찾는 말을 지웠다. 그래도 이 화면에 보이는 것만 받는다
    const saved = page.waitForEvent('download')
    await page.getByRole('button', { name: '엑셀로 내려받기' }).click()
    expect(open(readFileSync(await (await saved).path())).slice(1).map((row) => row[1])).toEqual([[name, 's']])
  }
})

test('체험 계정의 내려받기 한도를 넘으면 이유를 알리고 목록으로 돌아간다', async ({ page, request }) => {
  await sql(`insert into svc.user_account (university_id, issuer, subject, role) values (9, 'demo:FAILED', 'CAREER_STAFF', 'CAREER_STAFF') on conflict do nothing`)
  const account = { issuer: 'demo:FAILED', subject: 'CAREER_STAFF' }
  await request.post(`${SELF}/students/download`, { headers: { origin: SELF, cookie: `session=${await login(account)}` } }) // 볼 학생이 없으면 기록할 것도 없어 한도와 관계없다
  const slot = (await sql('select active_slot from svc.published_state'))[0].active_slot
  const key = '99999999-9999-4999-8999-999999999999'
  try {
    await sql(`insert into svc.department (slot, university_id, department_key, name, college) select $1, 9, k, n, '단과대' from (values ('010', '컴퓨터공학과'), ('020', '전기전자공학과'), ('030', '간호학과')) v(k, n)`, [slot])
    await sql(`insert into svc.student (slot, university_id, student_key, department_key, status_code, admission_year) values ($1, 9, $2, '010', 'GRADUATED', 2020)`, [slot, key])
    await sql(`insert into svc.student_scope (slot, university_id, student_key, career_scope, project_scope) values ($1, 9, $2, true, false)`, [slot, key])
    await page.context().addCookies([cookie(await login(account))])
    await page.goto('/students?status=GRADUATED')
    // DB의 정렬 설정과 관계없이 가나다순이다
    expect(await page.getByLabel('학과').locator('option').allInnerTexts()).toEqual(['모든 학과', '간호학과', '전기전자공학과', '컴퓨터공학과'])
    await page.getByRole('button', { name: '엑셀로 내려받기' }).click()
    await expect(page).toHaveURL('/students?status=GRADUATED&limited=1')
    await expect(page.locator('p[role=alert]')).toContainText('한 시간에 내려받을 수 있는 양')
    await expect(page.locator('#found')).toContainText('학생 1명')
  } finally {
    for (const t of ['student_scope', 'student', 'department']) await sql(`delete from svc.${t} where university_id = 9`)
  }
})

// ── 상세 ──

for (const [role, account] of Object.entries({ STUDENT, ...VIEWERS }) as [Viewer, Account][])
  test(`ROL-03 ROL-04 ${role}: 상세에는 권한 표의 항목만 있고, 열면 한 번 기록된다`, async ({ page, as }) => {
    const user = await fresh(account)
    const { key, no, name, phone, email } = await named('<script>')
    await as(user, '/students')
    if (role !== 'STUDENT') {
      // 목록을 보거나 이름에 마우스를 올리는 것만으로는 기록되지 않는다
      await page.getByLabel('이름 또는 학번').fill('script')
      await find(page)
      const link = page.getByRole('link', { name })
      await expect(link).toHaveCount(1)
      await link.hover()
      await page.waitForTimeout(500)
      expect(await logs(user.id)).toEqual([])
      await link.click()
    }
    await expect(page).toHaveURL(`/students/${key}`)
    await expect(page.locator('h1')).toHaveText(name) // ROL-06
    await expect(page.locator('main')).toContainText(`학번${no}`)
    expect(await page.evaluate(() => 'hacked' in window)).toBe(false)
    await page.waitForLoadState('networkidle')
    expect(await logs(user.id)).toEqual([{ university_id: 1, role, student_key: key, resource: 'STUDENT_DETAIL' }])
    await expect(page.locator('main')).toContainText(`전화${phone}`)
    await expect(page.locator('main')).toContainText(`이메일${email}`)

    const scope = documented()
    const allowed = (data: string) => scope[data]?.[role] !== '없음'
    const want = ['학사 정보', '취업 정보', ...(allowed('교과목 이수') ? ['교과목 이수'] : []), ...(allowed('LMS 이수') ? ['LMS 이수'] : []), '현장실습', '비교과 프로그램']
    expect((await page.locator('main h2').allTextContents()).map((t) => t.replace(/ 이수 \d+학점$/, '').trim())).toEqual(want)
    const one = async (query: string) => (await sql(`select array[${query.replace(' from', '] as cells from')} join svc.published_state on active_slot = x.slot where x.student_key = $1`, [key])).map((r) => r.cells as string[])
    if (allowed('교과목 이수')) {
      const rows = await one(`x.course_name, x.year || '년 ' || x.term || '학기', x.credits::float8::text, case when x.is_passed then '이수' else '미이수' end, g.raw_score::float8::text, g.letter_grade from svc.grade_record x join svc.grade_score g using (slot, university_id, grade_id)`)
      const scores = allowed('성적 원점수')
      expect(await table(page, '교과목 이수 표')).toEqual([['교과목', '학기', '학점', '이수', ...(scores ? ['점수', '등급'] : [])], ...rows.map((r) => r.slice(0, scores ? 6 : 4))])
      const html = await (await page.request.get(page.url())).text()
      expect([html.includes('raw_score') || html.includes('"점수"') || html.includes('>점수<'), html.includes(`>${rows[0]?.[4]}<`)]).toEqual([scores, scores])
    }
    if (allowed('LMS 이수')) expect((await table(page, 'LMS 이수 표')).slice(1).map((r) => r.slice(0, 3))).toEqual(await one(`x.course_name, case x.status_code when 'COMPLETED' then '이수' end, x.progress_pct::float8 || '%' from svc.lms_enrollment x`))
    expect((await table(page, '현장실습 표')).slice(1)).toEqual(await one(`c.name, x.year || '년', x.started_on || ' ~ ' || x.ended_on, case x.status_code when 'COMPLETED' then '이수' end from svc.internship x join svc.company c using (slot, university_id, company_key)`))
    expect((await table(page, '비교과 프로그램 표')).slice(1)).toEqual(await one(`x.program_name, x.year || '년', case x.status_code when 'COMPLETED' then '이수' end from svc.program_participation x`))
  })

test('졸업자의 취업 정보가 서비스 DB와 같다', async ({ page, as }) => {
  const rows = await sql(
    `select distinct on (outcome_code) student_key, survey_year, outcome_code, work_sido_code, employed_on::text from svc.employment join svc.published_state on active_slot = slot where university_id = 1 order by outcome_code, student_key`,
  )
  const words: Record<string, string> = { EMP_HEALTH_INS: '취업: 건강보험 직장가입자', UNKNOWN_UNREGISTERED: '미상(미등록)', UNKNOWN_QUARANTINED: '미상(격리)', EXC_FOREIGN: '제외: 외국인유학생' }
  expect(rows.map((r) => r.outcome_code).sort()).toEqual(Object.keys(words).sort())
  for (const r of rows) {
    await as(CAREER, `/students/${r.student_key}`)
    const section = page.locator('section[aria-labelledby=employment] dd')
    const job = r.outcome_code === 'EMP_HEALTH_INS'
    await expect(section).toHaveText([`${r.survey_year}년`, words[r.outcome_code] as string, '–', job ? { 'KR-26': '부산', 'KR-11': '서울' }[r.work_sido_code as string]! : '–', job ? (r.employed_on ?? '–') : '–'])
  }
})

test('코드의 이름이 설계서와 같다', async () => {
  const { OUTCOMES, SIDO, STATUS } = await import('@/lib/students')
  const doc = readFileSync('../docs/01_data-design.md', 'utf8')
  const section = (title: string) => doc.split(`### ${title}`)[1]!.split('\n### ')[0]!.split('\n').map((l) => l.split('|').map((c) => c.trim().replaceAll('`', '')))
  expect(STATUS).toEqual(Object.fromEntries(section('학적 상태').filter((r) => /^[A-Z_]+$/.test(r[1] ?? '')).map((r) => [r[1], r[2]])))
  const outcomes = section('졸업 후 상태')
  expect(OUTCOMES).toEqual({
    ...Object.fromEntries(outcomes.filter((r) => ['취업', '제외'].includes(r[1] ?? '')).map((r) => [r[2], `${r[1]}: ${r[3]}`])),
    NOT_EMPLOYED: outcomes.find((r) => r[2] === 'NOT_EMPLOYED')?.[3],
    ...Object.fromEntries(outcomes.filter((r) => r[1]?.startsWith('UNKNOWN_')).map((r) => [r[1], r[2]])),
  })
  expect(SIDO).toEqual(Object.fromEntries([...readFileSync('../pipeline/codes.toml', 'utf8').matchAll(/^"(KR-\d+)" = \["([^"]+)"/gm)].map((m) => [m[1], m[2]])))
})

// ── 막아야 하는 것 ──

test('ROL-02 볼 수 없는 학생의 주소는 없는 주소와 구별되지 않고, 기록되지 않는다', async ({ request }) => {
  const mine = new Set((await students('PROFESSOR')).map((s) => s.key))
  const others = (await students(null)).filter((s) => !mine.has(s.key))
  const [past] = await sql('select student_key as key from svc.advisor_assignment join svc.published_state on active_slot = slot where university_id = 1 and ended_on is not null')
  const foreign = (await students('PROFESSOR', 2))[0].key
  const user = await fresh(PROFESSOR)
  const none = '00000000-0000-4000-8000-000000000000'
  const clean = async (key: string) => {
    const answer = await as(request, user, `/students/${key}`)
    // 화면의 조각이 오는 순서는 같은 주소에서도 요청마다 조금씩 다르다
    const text = (await answer.text()).replaceAll(key, 'KEY').replaceAll('"])</script><script>self.__next_f.push([1,"', '')
    return [answer.status(), ...text.split('\\n').sort()]
  }
  const want = await clean(none)
  expect(want[0]).toBe(404)
  for (const key of [others[0].key, past.key, foreign, others[0].no, [...mine][0].toUpperCase(), `${[...mine][0]}x`, "' or 1=1"]) expect((await clean(key))[0], key).toBe(404)
  for (const key of [others[0].key, past.key, foreign]) expect(await clean(key), key).toEqual(want)
  expect(await logs(user.id)).toEqual([])
})

test('ROL-01 요청에 다른 대학이나 역할을 적어도 세션의 것만 쓴다', async ({ request }) => {
  const nuri = await students(null, 2)
  const lies = { university: '2', university_id: '2', universityId: '2', role: 'UNIV_ADMIN', user_id: '1' }
  const query = new URLSearchParams(lies)
  const headers = { ...Object.fromEntries(Object.entries(lies).map(([k, v]) => [`x-${k.replace('_', '-')}`, v])) }
  for (const path of ['/dashboard', '/students', '/operations']) {
    const token = await login(CAREER)
    const answer = await as(request, null, `${path}?${query}`, { headers: { ...headers, cookie: `session=${token}; university_id=2; role=UNIV_ADMIN` } })
    const text = await answer.text()
    expect(text.replace(/<[^>]+>/g, '')).toContain('가온대학교 취업지원 담당자')
    expect(text).not.toContain('누리대학교')
    expect(nuri.filter((s) => text.includes(s.no) || text.includes(s.key))).toEqual([])
  }
  const file = open(await (await download(request, CAREER, { ...lies, status: 'GRADUATED' }, headers)).body())
  expect(file.slice(1).map((r) => r[0]?.[0])).toEqual((await students('CAREER_STAFF')).filter((s) => s.status === 'GRADUATED').map((s) => s.no))
})

const other = async (page: Page, action: string, fields: string) => {
  await page.route('http://other.example/', (route) => route.fulfill({ contentType: 'text/html', body: `<form method="post" enctype="multipart/form-data" action="${SELF}${action}">${fields}</form><script>document.forms[0].submit()</script>` }))
  const answer = page.waitForResponse((r) => r.url().startsWith(SELF) && r.request().method() === 'POST')
  await page.goto('http://other.example/').catch(() => {}) // 바로 다른 주소로 넘어간다
  return (await answer).status()
}

test('ROL-07 다른 사이트가 보낸 내려받기, 로그아웃, 찾기는 처리하지 않는다', async ({ page, request }) => {
  const user = await fresh(CAREER)
  const token = await login(user)
  await page.context().addCookies([cookie(token)])
  const usable = async () => (await request.get(`${SELF}/students`, { headers: { cookie: `session=${token}` }, maxRedirects: 0 })).status()
  expect(await other(page, '/students/download', '')).toBe(403)
  const manifest = Object.entries<any>(JSON.parse(readFileSync('.next/server/server-reference-manifest.json', 'utf8')).node)
  for (const [id, { exportedName }] of manifest) if (exportedName !== 'demoLogin') await other(page, '/students', `<input name="$ACTION_ID_${id}"><input name="q" value="심은 말">`)
  expect(await usable()).toBe(200)
  expect((await page.context().cookies(`${SELF}/students`)).map((c) => c.name)).toEqual(['session'])
  // 브라우저의 쿠키 규칙에 기대지 않고 서버도 보낸 곳을 확인한다
  for (const origin of ['http://other.example', 'null', '', 'http://localhost:9999']) expect((await download(request, user, {}, { origin })).status(), origin).toBe(403)
  expect((await as(request, user, '/students/download', { method: 'POST' })).status()).toBe(403)
  expect(await logs(user.id)).toEqual([])
})

test('ROL-04 ROL-09 기록하지 못하면 보여주지 않고, 오류와 서버의 기록에 개인정보가 없다', async ({ page, as: visit, request }) => {
  const { key, no, name } = await named('기록실패')
  const user = await fresh(CAREER)
  await visit(user, `/students/${key}`)
  await expect(page.locator('h1')).toHaveText('화면을 불러오지 못했습니다')
  const answers = [await as(request, user, `/students/${key}`), await download(request, user)]
  for (const answer of answers) {
    expect(answer.status()).toBe(500)
    const text = await answer.text()
    for (const secret of [no, name, 'svc.', 'insert', '기록 실패', 'P0001']) expect(text.includes(secret), secret).toBe(false)
  }
  // 잘못된 값으로 DB 오류를 내려고 해도 정상으로 답한다
  for (const q of ['\u0000', '\ud800', `${'가'.repeat(500)}`, '이름GAON1']) {
    const answer = await as(request, user, '/students', { headers: { cookie: `session=${await login(user)}; student-search=${encodeURIComponent(q.isWellFormed() ? q : '%')}` } })
    expect(answer.status(), q.slice(0, 5)).toBe(200)
  }
  expect((await as(request, user, '/students', { headers: { cookie: `session=${await login(user)}; student-search=%ED%A0%80%` } })).status()).toBe(200)
  expect(await logs(user.id)).toEqual([])
  const log = readFileSync(process.env.SERVER_LOG as string, 'utf8')
  expect(log).toContain('DB 오류 P0001') // 관리자는 종류를 알 수 있다
  for (const secret of [no, name, 'NO-GAON', 'NO-NURI', '이름GAON', '이름NURI', 'example.invalid', '000-1234', 'svc.', 'insert into', 'select ', key]) expect(log.includes(secret), secret).toBe(false)
})

test('길거나 잘린 글자를 찾아도 오류가 나지 않고, 50자까지만 쓴다', async ({ page, as }) => {
  await as(CAREER, '/students')
  await page.waitForLoadState('networkidle')
  const box = page.getByLabel('이름 또는 학번')
  await box.evaluate((e) => e.removeAttribute('maxlength'))
  for (const [q, kept] of [[`${'a'.repeat(49)}😀`, `${'a'.repeat(49)}😀`], ['😀'.repeat(60), '😀'.repeat(50)], ['가'.repeat(5000), '가'.repeat(50)]] as const) {
    await box.fill(q)
    await find(page)
    await expect(page.locator('#found')).toContainText('학생 0명')
    await expect(box).toHaveValue(kept)
    await box.evaluate((e) => e.removeAttribute('maxlength'))
  }
})

test('프록시 뒤에서는 브라우저가 연 주소와 비교한다', async ({ request }) => {
  const go = async (origin: string) => (await download(request, CAREER, { status: 'WITHDRAWN' }, { origin, 'x-forwarded-host': 'public.example' })).status()
  expect([await go('https://public.example'), await go('https://other.example'), await go(SELF)]).toEqual([200, 403, 403])
})

test('찾는 이름은 주소에 남지 않고, 로그아웃하거나 다른 사람이 로그인하면 지워진다', async ({ page, context }) => {
  const saved = async () => (await context.cookies(`${SELF}/students`)).find((c) => c.name === 'student-search')
  const enter = async (name: string) => {
    await page.goto('/login')
    await page.getByRole('button', { name }).click()
    await expect(page).toHaveURL('/dashboard')
  }
  const visited: string[] = []
  page.on('request', (r) => visited.push(r.url()))
  for (const leave of ['logout', 'login'] as const) {
    await enter('가온대학교 취업지원 담당자')
    await page.goto('/students')
    await page.getByLabel('이름 또는 학번').fill('이름GAON1')
    await page.getByLabel('학적 상태').selectOption('GRADUATED')
    await page.getByRole('button', { name: '찾기' }).press('Enter')
    await expect(page).toHaveURL('/students?status=GRADUATED')
    expect(await saved()).toMatchObject({ httpOnly: true, secure: true, sameSite: 'Lax', path: '/students' })
    // 상세를 보고 돌아와도 찾던 것이 남아 있다
    await page.locator('tbody a').first().click()
    await expect(page).toHaveURL(/students\/[0-9a-f-]{36}$/)
    await page.goBack()
    await expect(page.getByLabel('이름 또는 학번')).toHaveValue('이름GAON1')
    if (leave === 'logout') {
      await page.getByRole('button', { name: '로그아웃' }).click()
      await expect(page).toHaveURL('/login')
    } else await enter('누리대학교 취업지원 담당자')
    expect(await saved()).toBeUndefined()
  }
  expect(visited.filter((url) => /GAON|%EC/i.test(url))).toEqual([])
})
