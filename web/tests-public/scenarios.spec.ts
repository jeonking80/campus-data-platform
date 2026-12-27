import { expect, type Page, test } from '@playwright/test'
import { login, open } from './help'

/** 기획서의 시나리오를 공개 주소에서 사람이 하는 순서대로 따라간다 (REL-04).
 *  2(원천을 멈추고 다시 실행)와 6(취업관리 시스템)은 공개 주소에 파이프라인과 Laravel이 없어 로컬에서만 확인한다 */
const rows = (page: Page, name: string) =>
  page.getByRole('region', { name, includeHidden: true }).locator('tr').evaluateAll((all) => all.map((r) => [...(r as HTMLTableRowElement).cells].map((c) => c.textContent?.trim() ?? '')))
const menu = (page: Page, name: string) => page.getByRole('banner').getByRole('link', { name, exact: true }).click()

test('시나리오 1: 중복이 섞여 들어온 날도 입력 = 적재 + 격리가 맞고 사유가 보인다', async ({ page }) => {
  await login(page, '플랫폼 데이터 운영자')
  await page.getByRole('navigation', { name: '기준일' }).getByRole('link', { name: '2026-12-20' }).click()
  await page.waitForURL(/day=2026-12-20/)
  // 올린 것은 7일치 변경 이력이라 섞인 오류가 2건이다. 오류 5건(1,205 = 1,200 + 5)은 로컬에서 본다
  expect(await rows(page, '취업 등록의 조사연도별 건수 표')).toContainEqual(['모든 대학', '2026년', '1,202', '1,200', '2', '0', '맞음'])
  const reasons = await rows(page, '격리 사유 표')
  for (const university of ['가온대학교', '누리대학교']) expect(reasons).toContainEqual([university, '취업 등록', '–', '똑같은 중복', '원인', '1'])
})

test('시나리오 3: 다른 대학의 학생 주소나 대학 번호를 보내도 보이지 않는다', async ({ page, browser }) => {
  const other = await (await browser.newContext()).newPage()
  await login(other, '누리대학교 취업지원 담당자')
  await open(other, new URL('/students', other.url()).href)
  const student = await other.locator('tbody a').first().evaluate((a) => (a as HTMLAnchorElement).pathname)
  await login(page, '가온대학교 취업지원 담당자')
  await page.waitForTimeout(2000)
  expect((await page.goto(new URL(student, page.url()).href))?.status()).toBe(404)
  for (const path of ['/dashboard?university_id=2&university=NURI', '/students?university_id=2&university=NURI']) {
    await open(page, new URL(path, page.url()).href)
    await expect(page.locator('body')).toContainText('가온대학교')
    await expect(page.locator('body')).not.toContainText('누리대학교')
  }
})

test('시나리오 4·7: 말로 묻기의 안내를 읽고 글로 물으면 근거가 있는 예시 답변이 나온다', async ({ page }) => {
  await login(page, '가온대학교 대학 관리자')
  await menu(page, 'AI 분석')
  await page.getByRole('button', { name: '말로 묻기' }).click()
  await expect(page.getByRole('group', { name: '말로 묻기 전에' })).toContainText('말소리가 브라우저를 만든 회사의 서버로 보내질 수 있습니다.')
  await page.getByRole('button', { name: '그만두기' }).click()
  await page.getByLabel('질문', { exact: true }).fill('컴퓨터공학과 취업률이 작년보다 왜 떨어졌어?')
  await page.getByRole('button', { name: '묻기', exact: true }).click()
  const answer = page.getByRole('article', { name: '답변' })
  await expect(answer.locator('.tag')).toHaveText('예시 답변')
  await expect(answer).toContainText('컴퓨터공학과 취업률이 작년보다 왜 떨어졌어?')
  await expect(answer.getByRole('listitem').first()).toContainText('산식')
  await expect(answer.getByRole('button', { name: '답변 듣기' })).toBeVisible()
})

test('시나리오 5: 예시 파일의 격리를 보고, 미달 항목에서 분자와 분모, 실행까지 따라간다', async ({ page }) => {
  await login(page, '가온대학교 사업단 담당자')
  await menu(page, '산학협력 성과')
  await page.getByRole('link', { name: '실적 파일 올리기' }).click()
  const wrong = page.getByRole('region', { name: '예시 파일에서 격리한 행 표' })
  await expect(wrong).toContainText('없는 학번')
  await expect(wrong).toContainText('중복')
  await menu(page, '산학협력 성과')
  await page.getByRole('row').filter({ hasText: '미달 주의' }).first().getByRole('link').click()
  await page.waitForURL(/industry\/\w+\?year=2026/)
  await expect(page.locator('section[aria-labelledby=goal]')).toContainText('상태미달 주의')
  await expect(page.locator('section[aria-labelledby=value]')).toContainText(/\(분자\)[\d,]+.*\(분모\)[\d,]+/)
  const runs = (await rows(page, '이 값을 만든 원천 표')).slice(1)
  expect(runs.length).toBeGreaterThan(0)
  for (const [, , run] of runs) expect(run).toMatch(/^\d{8}T\d{6}-[0-9a-f]{8}$/)
})
