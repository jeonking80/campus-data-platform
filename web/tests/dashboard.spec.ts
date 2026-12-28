import { metrics } from '@/lib/dashboard'
import { asUser } from '@/lib/db'
import { expect, GAON, login, NURI, PROFESSOR, sql, table, test } from './help'

const TILES = {
  EMP_RATE: ['취업률', '취업자', '취업대상자'],
  EMP_INFO_RATE: ['취업 정보 확보율', '상태 확인', '졸업자'],
  LOCAL_SETTLE_RATE: ['지역 정주율', '지역 내 취업자', '취업자'],
  LMS_COMPLETION_RATE: ['교육 이수율', '이수', '수강 등록'],
  PROGRAM_PART_RATE: ['비교과 참여율', '참여 학생', '재학생'],
  PROGRAM_COMPLETION_RATE: ['비교과 이수율', '이수', '참여'],
  COMPANY_COUNT: ['참여 기업', '개'],
  INTERN_STUDENTS: ['현장실습 참여 학생', '명'],
}
const EMPLOYMENT = ['EMP_RATE', 'EMP_INFO_RATE', 'LOCAL_SETTLE_RATE']
const EDUCATION = ['LMS_COMPLETION_RATE', 'PROGRAM_PART_RATE', 'PROGRAM_COMPLETION_RATE']
const QUALITY = ['UNREGISTERED_COUNT', 'QUARANTINED_COUNT', 'SIDO_UNKNOWN_COUNT']
const NONE = '데이터 없음'

/** 화면에 나와야 할 글자를 DB에서 만든다 */
async function answers(university: number, version: number) {
  const rows = await sql(
    `with m as (select m.*, m.metric_code ~ '_RATE$' as rate, m.metric_code = 'COMPANY_COUNT' as company from svc.metric_value m join svc.published_university using (release_id)
       where m.university_id = $1 and segment = '*' and formula_version = $2)
     select m.metric_code || m.ref_year || m.department_key as key, m.department_key, m.department_name, m.metric_code, m.ref_year, m.period_state as state, m.value::float8,
       case m.status when 'SUPPRESSED' then '비공개' when 'NOT_COMPUTABLE' then '계산 불가' else
         case when m.rate then to_char(m.value, 'FM990.0') || '%' else to_char(m.value, 'FM999,990') || case when m.company then '개' else '명' end end end as text,
       case when m.status = 'OK' then to_char(m.numerator, 'FM999,990') else '–' end as top, case when m.status = 'OK' then to_char(m.denominator, 'FM999,990') else '–' end as bottom,
       case when m.status <> 'OK' then null when y.status = 'OK' then case when m.value = y.value then '전년과 같음' else '전년보다 ' || case when m.value > y.value then '+' else '−' end ||
           case when m.rate then to_char(abs(m.value - y.value), 'FM990.0') || '%p' else to_char(abs(m.value - y.value), 'FM999,990') || case when m.company then '개' else '명' end end end
         when y.status = 'SUPPRESSED' then '전년 비교 비공개' else '전년 비교 계산 불가' end as yoy
     from m left join m y on y.metric_code = m.metric_code and y.ref_year = m.ref_year - 1 and y.department_key = m.department_key`,
    [university, version],
  )
  const found = new Map(rows.map((r) => [r.key, r]))
  return { rows, at: (code: string, year: number, department = '*') => found.get(`${code}${year}${department}`) }
}

for (const [id, name, user, version] of [[1, '가온대학교', GAON, 1], [2, '누리대학교', NURI, 2]] as const)
  test(`WEB-01 ${name}의 모든 연도에서 화면의 값이 서비스 DB의 값과 같다`, async ({ page, as }) => {
    const { rows, at } = await answers(id, version)
    // 직전에 게시한 값과 현장실습 참여 여부로 나눈 값이 섞이지 않는다
    expect((await asUser(await login(user), metrics))?.rows.length).toBe(rows.length)
    const years = [...new Set(rows.map((r) => r.ref_year))].filter(Boolean).sort((a, b) => b - a)
    expect(years.length).toBeGreaterThan(id === 1 ? 1 : 0)
    await as(user)
    await expect(page.getByRole('navigation', { name: '연도' }).getByRole('link')).toHaveText(years.map((y) => `${y}년`))
    const [release] = await sql(
      `select to_char(as_of_date, 'YYYY-MM-DD') as day, to_char(published_at at time zone 'Asia/Seoul', 'YYYY. FMMM. FMDD.') as published,
         to_char(industry_received_at at time zone 'Asia/Seoul', 'YYYY. FMMM. FMDD.') as received from svc.release join svc.published_university using (release_id) where release.university_id = $1`,
      [id],
    )
    const facts = page.locator('.facts')
    await expect(facts).toContainText(`데이터 기준일${release.day}`)
    await expect(facts).toContainText(`게시 시각${release.published}`)
    await expect(facts).toContainText(id === 1 ? `산학협력 실적 파일${release.received}` : '산학협력 실적 파일받은 파일 없음')
    await expect(facts).toContainText(`산식 버전${version}`)

    for (const year of years) {
      await page.goto(`/dashboard?year=${year}`)
      for (const [code, [title, top, bottom]] of Object.entries(TILES)) {
        const row = at(code, year)
        const tile = page.getByRole('article', { name: title, exact: true })
        // 끝나지 않은 기간은 지난해와의 차이가 아니라 지난해 값을 적는다. 덜 찬 값을 뺀 차이는 떨어진 것처럼 보인다
        const before = at(code, year - 1)
        const open = row?.state !== 'FINAL'
        const last = row?.value == null ? '' : !open ? (row.yoy ?? '') : `${year - 1}년${row.state === 'IN_PROGRESS' && before?.value != null ? ' 전체' : ''} ${before?.text ?? NONE}`
        await expect(tile.locator('h3, p'), `${year} ${code}`).toHaveText([title, row?.text ?? NONE, last])
        if (open) await expect(tile.locator('.up, .down')).toHaveCount(0)
        // 분자와 분모는 카드를 가리키면 보인다
        const hint = row?.top !== '–' && bottom && row ? `${top} ${row.top} / ${bottom} ${row.bottom}` : null
        expect(await tile.getAttribute('data-hint'), `${year} ${code}`).toBe(hint)
      }
      for (const [title, code] of [['취업', 'EMP_RATE'], ['교육', 'LMS_COMPLETION_RATE'], ['산학협력', 'COMPANY_COUNT']] as const) {
        const group = page.locator('section').filter({ has: page.getByRole('heading', { name: new RegExp(`^${title} ${year}`) }) })
        const state = at(code, year)?.state
        await expect(group.locator('h2 .tag'), `${year} ${title}`).toHaveText(state === 'PROVISIONAL' ? ['잠정'] : state === 'IN_PROGRESS' ? ['진행 중'] : [])
        await expect(group.locator('.tip-box')).toHaveText(state === 'PROVISIONAL' ? [/조사기준일/] : state === 'IN_PROGRESS' ? [/학년도가 끝나지 않아/] : [])
      }
      const [head, ...lines] = await table(page, '학과별 취업률 표')
      const whole = at('EMP_RATE', year)
      if (head) expect(head[1]).toBe(whole?.value != null ? `취업률대학 전체 ${whole.text}` : '취업률')
      const want = rows.filter((r) => r.metric_code === 'EMP_RATE' && r.ref_year === year && r.department_key !== '*').sort((a, b) => (b.value ?? -1) - (a.value ?? -1) || a.department_key.localeCompare(b.department_key))
      expect(lines).toEqual(want.map((r) => [r.department_name, r.text, r.top, r.bottom]))
      if (!want.length) await expect(page.getByRole('region', { name: '학과별 취업률 표' })).toHaveCount(0)

      const own = rows.filter((r) => [...EMPLOYMENT, ...EDUCATION].includes(r.metric_code) && r.ref_year === year && r.department_key !== '*')
      const split = [...EMPLOYMENT, ...EDUCATION].filter((c) => own.some((r) => r.metric_code === c))
      const departments = [...new Set(own.map((r) => r.department_key))].sort()
      const names = new Map(rows.map((r) => [r.department_key, r.department_name]))
      if (split.length > 1) {
        const [columns, ...cells] = await table(page, /^학과별 .+, .+ 표$/)
        expect(columns).toEqual(['학과', ...split.map((c) => TILES[c as keyof typeof TILES][0])])
        expect(cells.sort()).toEqual(departments.map((d) => [names.get(d), ...split.map((c) => at(c, year, d)?.text ?? NONE)]).sort())
      }
      expect((await table(page, /^졸업연도별 취업률/)).slice(1)).toEqual(years.map((y) => [`${y}년${y === 2026 ? '잠정' : ''}`, ...EMPLOYMENT.map((c) => at(c, y)?.text ?? NONE)]))
      expect((await table(page, /^졸업연도별 미상/)).slice(1)).toEqual(years.map((y) => [`${y}년${y === 2026 ? '잠정' : ''}`, ...QUALITY.map((c) => at(c, y)?.text ?? NONE)]))
      await expect(page.locator('p', { hasText: '학적 오류로 집계에서 빠진' }).locator('strong')).toHaveText(at('GRAD_QUARANTINED_COUNT', 0).text)
    }
  })

test('WEB-01 교수에게는 소속 학과의 값만 보이고, 대학 단위로만 계산하는 지표는 없다', async ({ page, as }) => {
  const { rows, at } = await answers(1, 1)
  const own = rows.filter((r) => r.department_key === '010')
  const years = [...new Set(own.map((r) => r.ref_year))].sort((a, b) => b - a)
  const codes = Object.keys(TILES).filter((c) => own.some((r) => r.metric_code === c)) as (keyof typeof TILES)[]
  expect(codes).toEqual(['EMP_RATE', 'EMP_INFO_RATE', ...EDUCATION])
  await as(PROFESSOR)
  await expect(page.locator('h1')).toHaveText('통합 대시보드 학과 010')
  for (const year of years) {
    await page.goto(`/dashboard?year=${year}`)
    await expect(page.locator('.tile h3')).toHaveText(codes.map((c) => TILES[c][0] as string))
    for (const c of codes) await expect(page.getByRole('article', { name: TILES[c][0], exact: true }).locator('p').first()).toHaveText(at(c, year, '010')?.text ?? NONE)
    expect((await table(page, /^연도별 취업률/)).slice(1)).toEqual(years.map((y) => [`${y}년${y === 2026 ? '잠정' : ''}`, ...['EMP_RATE', 'EMP_INFO_RATE'].map((c) => at(c, y, '010')?.text ?? NONE)]))
  }
  await expect(page.locator('main')).not.toContainText('대학 전체')
  await expect(page.locator('main table')).toHaveCount(1)
})

test('WEB-02 0.0%, 비공개, 계산 불가, 데이터 없음을 서로 다르게 보여준다', async ({ page, as }) => {
  await as(GAON)
  const rows = (await table(page, '학과별 취업률 표')).slice(1)
  const rates = Object.fromEntries(rows.map(([name, ...rest]) => [name, rest]))
  expect(rates['취업자가 없는 학과']).toEqual(['0.0%', '0', '20'])
  expect(rates['학과 050']).toEqual(['비공개', '–', '–'])
  expect(rates['취업대상자가 없는 학과']).toEqual(['계산 불가', '–', '–'])
  expect((await table(page, /^졸업연도별 취업률/)).at(-1)).toEqual(['2024년', '데이터 없음', '데이터 없음', '데이터 없음'])
  // 막대는 값이 있는 학과에만 있고, 길이가 값과 같다
  const bars = await page.locator('.rates .bar').first().locator('xpath=ancestor::table').locator('.bar').evaluateAll((all) => all.map((b) => [b.closest('tr')?.querySelector('.amount')?.textContent, (b as HTMLElement).style.width]))
  expect(bars.map(([text]) => text)).toEqual(rows.map((r) => r[1]).filter((text) => text?.endsWith('%')))
  for (const [text, width] of bars) expect(Number.parseFloat(width ?? '')).toBe(Number.parseFloat(text ?? ''))
  await page.goto('/dashboard?year=2024')
  await expect(page.getByRole('article', { name: '취업률', exact: true }).locator('p').first()).toHaveText('데이터 없음')
  // 네 가지의 뜻이 화면에 있다
  await expect(page.locator('.terms dt')).toHaveText(['비공개', '계산 불가', '데이터 없음', '잠정, 진행 중'])
})

test('WEB-02 지난해가 비공개이면 견주는 줄에도 값이 없고 비공개라고 적는다', async ({ page, as }) => {
  const { at } = await answers(2, 2)
  expect(at('EMP_RATE', 2025).text).toBe('비공개')
  await as(NURI)
  await expect(page.getByRole('article', { name: '취업률', exact: true }).locator('p')).toHaveText([at('EMP_RATE', 2026).text, '2025년 비공개'])
})

test('WEB-03 갱신에 실패하면 직전 기준일과 실패한 원천을 보여준다', async ({ page, as }) => {
  await as(NURI)
  await expect(page.locator('.alert')).toHaveText('갱신 실패 2026-12-20 처리가 끝나지 않았습니다. 실패한 원천: LMS. 아래는 2026-12-19 기준의 직전 결과입니다.')
  await expect(page.locator('.facts')).toContainText('데이터 기준일2026-12-19')
  await as(GAON)
  await expect(page.locator('.facts')).toContainText('데이터 기준일2026-12-20')
  await expect(page.locator('.alert')).toHaveCount(0)
})

test('WEB-03 게시한 적이 없으면 0이 아니라 데이터 없음으로 보여준다', async ({ page, as }) => {
  await as({ issuer: 'demo:EMPTY', subject: 'UNIV_ADMIN' })
  await expect(page.locator('.facts')).toHaveText('데이터 기준일데이터 없음')
  await expect(page.locator('.empty')).toBeVisible()
  await expect(page.locator('.alert, .tile, table')).toHaveCount(0)
  await as({ issuer: 'demo:FAILED', subject: 'UNIV_ADMIN' })
  await expect(page.locator('.alert')).toHaveText('갱신 실패 2026-12-20 처리가 끝나지 않았습니다. 실패한 원천: 학사. 아직 게시한 결과가 없습니다.')
  await expect(page.locator('.tile, table')).toHaveCount(0)
})

test('주소의 연도가 틀리면 가장 최근 연도를 보여준다', async ({ page, as }) => {
  for (const query of ['?year=1999', '?year=abc', '?year=2025&year=2024', '?year=0']) {
    await as(GAON, `/dashboard${query}`)
    await expect(page.getByRole('navigation', { name: '연도' }).locator('[aria-current]')).toHaveText('2026년')
  }
})
