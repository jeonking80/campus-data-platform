import { existsSync, readdirSync, readFileSync } from 'node:fs'
import AxeBuilder from '@axe-core/playwright'
import type { Page } from '@playwright/test'
import { REASONS, TABLES } from '@/lib/operations'
import { CLOSED } from '../playwright.config'
import { CAREER, cookie, expect, GAON, login, NURI, PROJECT, sql, table, test } from './help'

/** 산학협력 실적 엑셀 올리기 (KPI-09). 형식을 검사하는 규칙은 tests/pipeline/test_files.py가 본다 */
const example = JSON.parse(readFileSync('src/lib/industry-example.json', 'utf8')) as { tables: any[]; items: any[] }
const FILE = process.env.INDUSTRY_FILE as string
const place = (univ: string) => `${process.env.INDUSTRY_INBOX}/${univ}/industry`
const form = (page: Page) => page.getByRole('form', { name: '실적 파일 올리기' })
async function send(page: Page, file: string | { name: string; mimeType: string; buffer: Buffer }) {
  await form(page).locator('input[type=file]').setInputFiles(file)
  await form(page).getByRole('button', { name: '올리기' }).click()
}

test('KPI-09 올린 파일은 로그인한 계정의 대학에만 들어가고, 거부한 파일은 먼저 받은 파일을 바꾸지 않는다', async ({ page, as }) => {
  test.slow()
  const said = form(page).getByRole('status')
  await as(PROJECT, '/industry')
  await page.getByRole('link', { name: '실적 파일 올리기' }).click()
  // 다른 대학의 값을 끼워 넣어도 쓰지 않는다
  await form(page).evaluate((f) => ['univ', 'university'].forEach((name) => f.insertAdjacentHTML('beforeend', `<input type="hidden" name="${name}" value="NURI">`)))
  await send(page, FILE)
  await expect(said).toHaveText('형식을 확인하고 받았습니다: 기업 1행, 기업 활동 1행, 현장실습 1행, 사업 목표 1행. 행의 검사와 반영은 다음 수집에서 합니다.')
  const kept = () => readFileSync(`${place('GAON')}/industry.xlsx`).equals(readFileSync(FILE))
  expect([kept(), readdirSync(place('GAON')), existsSync(place('NURI'))]).toEqual([true, ['industry.xlsx'], false])

  // 화면의 검사를 건너뛰어도 서버가 거부한다
  await form(page).evaluate((f) => ((f as HTMLFormElement).noValidate = true))
  const type = 'application/octet-stream'
  for (const [buffer, reason] of [[Buffer.from('기업번호'), '거부했습니다: 엑셀 파일을 읽을 수 없음'], [Buffer.alloc(10 * 2 ** 20 + 1), '거부했습니다: 10MB를 넘는 파일'], [Buffer.alloc(0), '올릴 파일을 고르세요']] as const) {
    await send(page, { name: '실적.xlsx', mimeType: type, buffer })
    await expect(said).toContainText(reason)
    expect(kept()).toBe(true)
  }

  // 화면을 연 뒤에 다른 사람으로 바뀌면 그 사람의 권한과 대학을 따른다
  for (const user of [CAREER, GAON, { ...NURI, subject: 'DATA_OPERATOR', issuer: 'demo:PLATFORM' }]) {
    await page.context().addCookies([cookie(await login(user))])
    await send(page, FILE)
    await expect(said).toHaveText('사업단 담당자만 올릴 수 있습니다.')
  }
  expect(existsSync(place('NURI'))).toBe(false)
  await page.context().addCookies([cookie(await login({ ...NURI, subject: 'PROJECT_STAFF' }))])
  await send(page, FILE)
  await expect(said).toContainText('형식을 확인하고 받았습니다')
  expect(readdirSync(place('NURI'))).toEqual(['industry.xlsx'])
})

test('10MB를 넘는 파일은 보내기 전에 알려준다', async ({ page, as }) => {
  await as(PROJECT, '/industry/upload')
  const input = form(page).locator('input[type=file]')
  await input.setInputFiles({ name: '실적.xlsx', mimeType: 'application/octet-stream', buffer: Buffer.alloc(10 * 2 ** 20 + 1) })
  expect(await input.evaluate((i) => (i as HTMLInputElement).validationMessage)).toBe('10MB를 넘는 파일은 올릴 수 없습니다.')
  await input.setInputFiles(FILE)
  expect(await input.evaluate((i) => (i as HTMLInputElement).validationMessage)).toBe('')
})

test('최근 검사 결과는 소속 대학의 산학협력 실행과 같다', async ({ page, as }) => {
  for (const [user, university] of [[PROJECT, 1], [GAON, 1], [{ ...NURI, subject: 'PROJECT_STAFF' }, 2]] as const) {
    const runs = await sql(`select to_char(as_of_date, 'YYYY-MM-DD') as day, status, read_count, valid_count, quarantined_count, run_id from svc.pipeline_run where university_id = $1 and source_code = 'INDUSTRY' order by started_at desc, run_id desc limit 5`, [university])
    expect(runs.length).toBeGreaterThan(0)
    await as(user, '/industry/upload')
    const status = { ACCEPTED: '승인', BLOCKED: '중단', FAILED: '실패' } as Record<string, string>
    const shown = (await table(page, '최근 검사 결과 표')).slice(1)
    expect(shown.map(([day, result, ...rest]) => [day, result!.split(' (')[0], ...rest])).toEqual(
      runs.map((r) => [r.day, status[r.status], ...[r.read_count, r.valid_count, r.quarantined_count].map((n) => n?.toLocaleString('ko-KR') ?? '–'), r.run_id]),
    )
  }
})

test('올리기를 끈 서버는 예시 파일의 검증 결과만 보여주고 파일을 받지 않는다', async ({ page }) => {
  const issuer = 'https://idp.example/project'
  await sql(`insert into svc.sso_config (issuer, university_id, client_id) values ($1, 1, 'test') on conflict do nothing`, [issuer])
  await sql(`insert into svc.user_account (university_id, issuer, subject, role) values (1, $1, 'STAFF', 'PROJECT_STAFF') on conflict do nothing`, [issuer])
  const off = `http://localhost:${CLOSED}`
  await page.context().addCookies([cookie(await login({ issuer, subject: 'STAFF' }))])
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto(`${off}/industry/upload`)
  await expect(form(page)).toHaveCount(0)
  expect((await table(page, '예시 파일의 건수 표')).slice(1)).toEqual(example.tables.map((t) => [TABLES[t.source_table], ...[t.read_count, t.valid_count, t.quarantined_count].map(String)]))
  expect((await table(page, '예시 파일에서 격리한 행 표')).slice(1)).toEqual(example.items.map((r) => [TABLES[r.source_table], `${r.row_no + 1}행`, r.column_name ?? '–', REASONS[r.reason_code]]))
  expect((await new AxeBuilder({ page }).analyze()).violations.map((v) => v.id)).toEqual([])
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390)
  // 양식이 없어도 바로 보낼 수는 있다
  const actions = Object.entries<any>(JSON.parse(readFileSync('.next/server/server-reference-manifest.json', 'utf8')).node)
  const [id] = actions.find(([, a]) => a.exportedName === 'submitIndustry') as [string, unknown]
  const answer = await page.request.post(`${off}/industry/upload`, { headers: { origin: off, 'next-action': id }, multipart: { '1_file': { name: '실적.xlsx', mimeType: 'application/octet-stream', buffer: readFileSync(FILE) }, 0: '[null,"$K1"]' } })
  expect(await answer.text()).toContain('이 주소에서는 파일을 받지 않습니다.')
})
