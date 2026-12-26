import { expect, type Page, test } from '@playwright/test'

/** 시험이 만든 파일과, 게시한 뒤에 DB에서 읽은 값 */
const { file, day, run, read, valid, students } = JSON.parse(process.env.SCENARIO as string)
const number = (n: number) => n.toLocaleString('ko-KR')

async function login(page: Page, name: string) {
  await page.goto('/login')
  await page.getByRole('button', { name, exact: true }).click()
  await page.waitForURL('/dashboard')
}

test('올리기: 사업단 담당자가 실적 엑셀을 올린다', async ({ page }) => {
  await login(page, '가온대학교 사업단 담당자')
  await page.getByRole('link', { name: '산학협력 성과' }).click()
  await page.getByRole('link', { name: '실적 파일 올리기' }).click()
  await page.locator('input[type=file]').setInputFiles(file)
  await page.getByRole('button', { name: '올리기' }).click()
  await expect(page.getByRole('status')).toContainText('형식을 확인하고 받았습니다')
})

test('따라가기: 미달 항목에서 근거와 격리 사유까지 이어진다', async ({ page }) => {
  await login(page, '가온대학교 사업단 담당자')
  await page.goto('/industry/upload')
  const last = page.getByRole('region', { name: '최근 검사 결과 표' }).locator('tbody tr').first()
  await expect(last.locator('th, td')).toHaveText([day, '승인', number(read), number(valid), '2', run])

  await page.goto('/industry')
  const risk = page.getByRole('row').filter({ hasText: '현장실습 참여 학생' })
  await expect(risk).toContainText('미달 주의')
  await risk.getByRole('link').click()
  await expect(page.locator('section[aria-labelledby=value]')).toContainText(`${number(students)}명`)
  await expect(page.locator('section[aria-labelledby=goal]')).toContainText('목표100,000명')
  const source = page.getByRole('region', { name: '이 값을 만든 원천 표' }).getByRole('row').filter({ hasText: '산학협력 실적' })
  await expect(source).toContainText(run)
  await expect(source.locator('td').last()).toHaveText('2')

  // 격리한 행과 사유는 대학 관리자가 이어서 본다
  await page.context().clearCookies()
  await login(page, '가온대학교 대학 관리자')
  await page.goto(`/operations?day=${day}`)
  const reasons = page.getByRole('row')
  await expect(reasons.filter({ hasText: '현장실습' }).filter({ hasText: '없는 학번' }).first()).toBeAttached()
  await expect(reasons.filter({ hasText: '기업' }).filter({ hasText: '똑같은 중복' }).first()).toBeAttached()
})
