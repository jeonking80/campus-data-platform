import type { Page } from '@playwright/test'
import { CAREER, expect, GAON, PROJECT, sql, STUDENT, table, test } from './help'

/** 누르고 가리켰을 때의 동작: 카드로 그래프 바꾸기, 상태로 고르기, 줄 세우기, 도움말 */
const tip = (page: Page) => page.locator('[role=tooltip]:popover-open')
const numbers = (cells: (string | undefined)[]) => cells.map((c) => Number.parseFloat(c!.replaceAll(',', '')))

test('첫 화면(1440×900)에 핵심 지표, 확인할 일, 그래프 두 개가 모두 보인다', async ({ page, as }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await as(PROJECT)
  await expect(page.locator('.todo a').first()).toBeInViewport({ ratio: 1 })
  for (const card of await page.locator('.tile').all()) await expect(card).toBeInViewport({ ratio: 1 })
  for (const id of ['trend', 'compare']) await expect(page.locator(`section[aria-labelledby=${id}]`)).toBeInViewport({ ratio: 1 })
  expect((await page.getByRole('navigation', { name: '주 메뉴' }).boundingBox())!.width).toBeLessThan(100)
})

test('지표 카드를 누르면 새로 받지 않고 두 그래프가 그 지표로 바뀐다', async ({ page, as }) => {
  await as(GAON)
  const card = page.getByRole('article', { name: '교육 이수율' }).getByRole('button')
  await expect(card).toHaveAttribute('aria-pressed', 'false')
  await page.waitForLoadState('networkidle')
  const asked: string[] = []
  page.on('request', (r) => /woff2/.test(r.url()) || asked.push(r.url()))
  await card.press('Enter')
  await expect(card).toHaveAttribute('aria-pressed', 'true')
  await expect(page.locator('#trend')).toHaveText('교육 이수율 추이')
  await expect(page.locator('#compare')).toHaveText('학과별 교육 이수율')
  await expect(page.getByRole('region', { name: '학과별 교육 이수율 표' })).toBeVisible()
  expect(asked).toEqual([])
})

test('추이 그래프를 가리키면 그해의 값이 뜨고, 범례로 선을 끈다', async ({ page, as }) => {
  await as(GAON)
  const chart = page.locator('section[aria-labelledby=trend]')
  const lines = chart.locator('.recharts-line')
  await expect(lines).toHaveCount(6) // 지표마다 끝난 기간의 실선과 잠정의 점선
  const [row] = await sql(`select to_char(value, 'FM990.0') || '%' as text from svc.metric_value join svc.published_university using (release_id) where metric_value.university_id = 1 and metric_code = 'EMP_RATE' and formula_version = 1 and segment = '*' and department_key = '*' and ref_year = 2026`)
  const last = (await chart.getByText('2026년', { exact: true }).boundingBox())!
  await page.mouse.move(last.x - 5, last.y - 90)
  await page.mouse.move(last.x + last.width / 2, last.y - 90)
  await expect(chart.locator('.recharts-tooltip-wrapper')).toContainText('2026년잠정')
  await expect(chart.locator('.recharts-tooltip-wrapper')).toContainText(`취업률${row.text}`)
  await chart.getByText('취업 정보 확보율').first().click()
  await expect(lines).toHaveCount(4)
})

test('목표 표는 상태로 고르고 열의 이름으로 줄을 세운다', async ({ page, as }) => {
  await as(PROJECT, '/industry')
  const all = (await table(page, '목표 대비 실적 표')).slice(1)
  await page.locator('.counts button', { hasText: '미달 주의' }).click()
  expect((await table(page, '목표 대비 실적 표')).slice(1)).toEqual(all.filter((r) => r[1] === '미달 주의'))
  await page.locator('.counts button', { hasText: '전체 지표' }).click()
  const header = page.getByRole('region', { name: '목표 대비 실적 표' }).getByRole('columnheader', { name: '달성률' })
  const rates = async () => (await table(page, '목표 대비 실적 표')).slice(1).map((r) => r[2]!)
  for (const [state, sign] of [['descending', -1], ['ascending', 1]] as const) {
    await header.getByRole('button').click()
    await expect(header).toHaveAttribute('aria-sort', state)
    const shown = await rates()
    const known = shown.filter((r) => r.endsWith('%'))
    expect(numbers(known)).toEqual(numbers(known).sort((a, b) => sign * (a - b)))
    expect(shown.slice(0, known.length)).toEqual(known) // 값이 없는 줄은 어느 쪽으로 세워도 뒤에 있다
  }
  await header.getByRole('button').click() // 세 번째는 처음 차례로
  await expect(header).not.toHaveAttribute('aria-sort')
  expect((await table(page, '목표 대비 실적 표')).slice(1)).toEqual(all)
})

test('여러 쪽인 목록은 서버가 모든 쪽을 통틀어 세우고, 정한 열이 아니면 무시한다', async ({ page, as }) => {
  await as(PROJECT, '/industry/companies')
  await page.getByRole('columnheader', { name: '현장실습 건수' }).getByRole('link').click()
  await expect(page).toHaveURL(/sort=-interns/)
  const [top] = await sql('select count(*)::int as n from svc.internship i join svc.published_state on active_slot = i.slot where university_id = 1 group by company_key order by 1 desc limit 1')
  const shown = numbers((await table(page, '참여 기업 목록 표')).slice(1).map((r) => r[6]))
  expect(shown[0]).toBe(top.n)
  expect(shown).toEqual(shown.toSorted((a, b) => b - a))
  // 대학 관리자는 볼 수 없는 실습 건수로 줄을 세워 알아낼 수도 없다
  await as(GAON, '/industry/companies')
  const plain = await table(page, '참여 기업 목록 표')
  for (const sort of ['-interns', 'completed', "name' desc--"]) {
    await page.goto(`/industry/companies?sort=${encodeURIComponent(sort)}`)
    expect(await table(page, '참여 기업 목록 표'), sort).toEqual(plain)
  }
  await as(CAREER, '/students?sort=-no')
  const numbersOf = (await table(page, /^학생/)).slice(1).map((r) => r[0]!)
  expect(numbersOf).toEqual(numbersOf.toSorted().reverse())
})

test('설명은 화면에 늘어놓지 않고, 가리키거나 초점을 옮긴 곳 옆에 뜬다', async ({ page, as }) => {
  await as(PROJECT, '/industry')
  await expect(page.locator('main')).not.toContainText('두 집단의 차이이며', { useInnerText: true })
  await expect(tip(page)).toHaveCount(0)
  // 마우스로 상태의 이름을 가리키면 그 말의 뜻만
  const badge = page.locator('.badge', { hasText: '미달 주의' }).first()
  await badge.hover()
  await expect(tip(page)).toHaveText('달성률 80% 미만')
  const [at, shown] = [(await badge.boundingBox())!, (await tip(page).boundingBox())!]
  expect(Math.abs(shown.y - at.y)).toBeLessThan(80)
  // 키보드로도 뜨고 Esc로 닫힌다
  await page.mouse.move(0, 0)
  const mark = page.locator('section[aria-labelledby=interns]').getByRole('button', { name: '도움말' })
  await mark.focus()
  await page.keyboard.press('Shift+Tab')
  await page.keyboard.press('Tab')
  await expect(tip(page)).toContainText('실습의 효과를 뜻하지 않습니다')
  await expect(mark).toHaveAccessibleDescription(/실습의 효과를 뜻하지 않습니다/)
  await page.keyboard.press('Escape')
  await expect(tip(page)).toHaveCount(0)
  // AI 화면의 답을 만드는 방법도 물음표 안에만 있다
  await page.goto('/ai')
  await expect(page.locator('main')).not.toContainText('답을 만드는 방법', { useInnerText: true })
})

test('손가락으로 물음표를 누르면 도움말이 화면 안에 뜬다', async ({ browser, as, page, context }) => {
  await as(GAON)
  const phone = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, storageState: await context.storageState() })
  const small = await phone.newPage()
  await small.goto(page.url())
  await small.getByRole('button', { name: '표시 기준' }).tap()
  const box = (await tip(small).boundingBox())!
  expect(box.x).toBeGreaterThanOrEqual(0)
  expect(box.x + box.width).toBeLessThanOrEqual(390)
  await small.locator('h1').tap()
  await expect(tip(small)).toHaveCount(0)
  // 지표 카드를 누르면 그래프가 바뀌면서 분자와 분모도 뜬다
  const card = small.getByRole('article', { name: '취업 정보 확보율' })
  await card.tap()
  await expect(card.getByRole('button')).toHaveAttribute('aria-pressed', 'true')
  await expect(tip(small)).toHaveText((await card.getAttribute('data-hint'))!)
  await phone.close()
})

test('학생 상세의 긴 이메일은 낱말 가운데서 끊기지 않는다', async ({ page, as }) => {
  await as(STUDENT, '/students')
  const email = page.locator('dd', { hasText: '@' })
  for (const width of [1440, 1024, 390, 320]) {
    await page.setViewportSize({ width, height: 900 })
    const lines = await email.evaluate((dd) => {
      const range = document.createRange()
      return [...dd.childNodes].filter((n) => n.nodeType === Node.TEXT_NODE).map((n) => (range.selectNodeContents(n), range.getClientRects().length))
    })
    expect(lines, String(width)).toEqual([1, 1])
  }
})

test('도움말은 안의 글을 누르거나 끌어도 남고, 같은 단추나 바깥을 누르면 닫힌다', async ({ page, as }) => {
  await as(GAON)
  const mark = page.getByRole('button', { name: '표시 기준' })
  await mark.click()
  const box = (await tip(page).boundingBox())!
  await page.mouse.click(box.x + 60, box.y + 30)
  await expect(tip(page)).toHaveCount(1)
  // 글을 끌어 고르다가 바깥에서 놓아도, 마우스가 떠나도 남는다
  await page.mouse.move(box.x + 60, box.y + 30)
  await page.mouse.down()
  await page.mouse.move(box.x - 80, box.y + box.height + 60, { steps: 4 })
  await page.mouse.up()
  await page.waitForTimeout(400)
  await expect(tip(page)).toHaveCount(1)
  await mark.click()
  await expect(tip(page)).toHaveCount(0)
  await mark.click()
  await expect(tip(page)).toHaveCount(1)
  await page.locator('h1').click()
  await expect(tip(page)).toHaveCount(0)
})

test('지표 카드의 분자와 분모를 화면 낭독기도 읽는다', async ({ page, as }) => {
  await as(GAON)
  const card = page.getByRole('article', { name: '취업률' })
  await expect(card.getByRole('button')).toHaveAccessibleDescription((await card.getAttribute('data-hint'))!)
})

test('표에 세로 스크롤이 생기지 않는다', async ({ page, as }) => {
  await as(GAON)
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 })
    for (const url of ['/dashboard', '/industry']) {
      await page.goto(url)
      expect(await page.locator('.scroll').evaluateAll((all) => all.filter((e) => e.scrollHeight > e.clientHeight).map((e) => e.getAttribute('aria-label')))).toEqual([])
    }
  }
})

test('실적을 계산할 수 없는 해에도 그해의 목표 선이 그려진다', async ({ page, as }) => {
  await as(GAON, '/industry')
  await page.goto('/industry/INTERN_STUDENT_RATE?year=2026')
  const rows = (await table(page, /^연도별/)).slice(1)
  const goals = rows.filter((r) => /\d/.test(r[4]!))
  expect(goals.some((r) => r[3] === '계산 불가')).toBe(true)
  await expect(page.locator('.recharts-surface .goal')).toHaveCount(goals.length)
})
