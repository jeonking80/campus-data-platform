import { expect, GAON, login, NURI, PROJECT, sql, table, test } from './help'

/** 산학협력 성과 화면 (KPI-06~08, KPI-10). 정답은 뷰를 거치지 않고 저장한 값에서 다시 계산한다 */
const NAMES: Record<string, string> = {
  COMPANY_COUNT: '참여 기업',
  INTERN_STUDENTS: '현장실습 참여 학생',
  INTERN_COMPLETION_RATE: '현장실습 수료율',
  INTERN_STUDENT_RATE: '현장실습 이수학생 비율',
  INTERN_WEIGHTED_RATE: '사업용 가중 이수학생 비율최대 150%',
  WEIGHTED_EMP_RATE: '사업용 가중 취업률최대 70%',
  PROGRAM_PART_RATE: '비교과 참여율',
  PROGRAM_COMPLETION_RATE: '비교과 이수율',
  LOCAL_EMP_COUNT: '지역 내 취업자',
  LOCAL_SETTLE_RATE: '지역 정주율',
  LOCAL_EMP_RATE: '지역 내 취업률',
  OUTSIDE_EMP_RATE: '지역 외 취업률',
  EMP_RATE: '취업률',
  EMP_INFO_RATE: '취업 정보 확보율',
  LMS_COMPLETION_RATE: '교육 이수율',
}
const ORDER = Object.keys(NAMES)
const GRADUATES = /EMP_|LOCAL_/
const unit = (code: string) => (code.endsWith('_RATE') ? '%' : code === 'COMPANY_COUNT' ? '개' : '명')
const number = (n: number, digits = 0) => n.toLocaleString('ko-KR', { minimumFractionDigits: digits, maximumFractionDigits: 1 })
const text = (code: string, n: number | null) => (n === null ? '–' : number(n, unit(code) === '%' ? 1 : 0) + unit(code))
const sign = (n: number) => (n > 0 ? '+' : n < 0 ? '−' : '')

/** 지금 게시의 대학 전체 값. 달성률과 증가율은 십진수로 계산해 소수 첫째 자리로 반올림한다 */
async function answers(university: number, version: number) {
  const rows = await sql(
    `select metric_code as code, ref_year as year, status, segment, target_state, period_state, numerator::float8, denominator::float8, value::float8, target_value::float8 as target, base_year, base_value::float8 as base,
       case when target_value > 0 then round(value / target_value * 100, 1)::float8 end as pct, case when base_value > 0 then round((value / base_value - 1) * 100, 1)::float8 end as growth
     from svc.metric_value join svc.published_university using (release_id) where metric_value.university_id = $1 and formula_version = $2 and department_key = '*'`,
    [university, version],
  )
  return rows.filter((r) => ORDER.includes(r.code)).sort((a, b) => ORDER.indexOf(a.code) - ORDER.indexOf(b.code))
}

type Row = Awaited<ReturnType<typeof answers>>[number]
const WORD: Record<string, string> = { SUPPRESSED: '비공개', NOT_COMPUTABLE: '계산 불가' }
const level = (pct: number) => (pct >= 100 ? '달성' : pct >= 80 ? '진행' : '미달 주의')
const tag = (r: Row) => ({ PROVISIONAL: '잠정', IN_PROGRESS: '진행 중' })[r.period_state as string] ?? ''
const gap = (r: Row) => `${text(r.code, Math.abs(Math.round((r.value - r.target) * 10) / 10))}${unit(r.code) === '%' ? 'p' : ''} ${r.value >= r.target ? '초과' : '부족'}`
/** 표의 한 줄. 지표별 표에는 마지막 칸 앞에 대상이 있고, 그 칸에 기준연도를 적는다 */
const line = (r: Row, all = false) => [
  r.pct === null || r.status !== 'OK' ? '–' : level(r.pct),
  WORD[r.status] ?? (r.pct === null ? '계산 불가' : `${number(r.pct, 1)}%`),
  WORD[r.status] ?? text(r.code, r.value),
  text(r.code, r.target),
  r.pct === null || r.status !== 'OK' ? '–' : gap(r),
  ...(all ? [`${r.year}${GRADUATES.test(r.code) ? '년 졸업자' : '학년도'}${tag(r)}`] : []),
  WORD[r.status] ?? (r.growth === null ? '계산 불가' : `${all ? `${r.base_year}년보다 ` : ''}${sign(r.growth)}${number(Math.abs(r.growth), 1)}% (${sign(r.value - r.base)}${text(r.code, Math.abs(r.value - r.base))}${unit(r.code) === '%' ? 'p' : ''})`),
]

for (const [id, name, user, version] of [[1, '가온대학교', PROJECT, 1], [2, '누리대학교', { ...NURI, subject: 'PROJECT_STAFF' }, 2]] as const)
  test(`KPI-06 KPI-07 ${name}의 모든 연도에서 목표, 실적, 달성률, 상태가 저장한 값에서 계산한 것과 같다`, async ({ page, as }) => {
    const rows = await answers(id, version)
    const years = [...new Set(rows.map((r) => r.year))].sort((a, b) => b - a)
    await as(user, '/industry')
    await expect(page.locator('h1')).toHaveText('산학협력 성과')
    await expect(page.getByRole('navigation', { name: '연도' }).getByRole('link')).toHaveText(years.map((y) => `${y}년`))
    for (const year of years) {
      await page.goto(`/industry?year=${year}`)
      const all = rows.filter((r) => r.year === year && r.segment === '*')
      const goals = all.filter((r) => r.target_state !== 'NONE')
      if (goals.length) {
        const shown = await table(page, '목표 대비 실적 표')
        expect(shown[0]).toEqual(['지표', '상태', '달성률', '실적', '목표', '목표까지', '대상', '기준연도 대비'])
        // 손볼 것부터: 달성률이 낮은 차례이고, 계산하지 못한 것은 뒤에 온다
        const order = goals.toSorted((a, b) => (a.status === 'OK' ? (a.pct ?? Infinity) : Infinity) - (b.status === 'OK' ? (b.pct ?? Infinity) : Infinity))
        expect(shown.slice(1), `${year}`).toEqual(order.map((r) => [NAMES[r.code], ...line(r, true)]))
        const count = (word: string) => goals.filter((r) => (r.pct === null || r.status !== 'OK' ? '달성률 없음' : level(r.pct)) === word).length
        await expect(page.locator('.counts button')).toHaveText([`전체 지표${goals.length}개`, ...['미달 주의', '진행', '달성', ...(count('달성률 없음') ? ['달성률 없음'] : [])].map((w) => `${w}${count(w)}개`)])
      } else await expect(page.locator('section[aria-labelledby=goals] .empty')).toHaveText(id === 1 ? '이 연도에는 정한 목표가 없습니다.' : /승인된 산학협력 실적 파일이 없어/)
      // 목표가 없는 지표는 표에 칸을 두지 않고 따로 보여준다
      const others = all.filter((r) => r.target_state === 'NONE' && ORDER.indexOf(r.code) < 12)
      await expect(page.locator('.tile h3')).toHaveText(others.map((r) => NAMES[r.code]!.replace(/최대.+$/, '')))
      await expect(page.locator('.tile h3 + p')).toHaveText(others.map((r) => WORD[r.status] ?? text(r.code, r.value)))
    }
  })

test('KPI-06 달성률의 경계에서 상태가 정한 대로 나뉜다', async ({ page, as }) => {
  await as(NURI, '/industry?year=2026')
  const shown = Object.fromEntries((await table(page, '목표 대비 실적 표')).map((r) => [r[0], r.slice(1, 3).reverse()]))
  expect(shown).toMatchObject({
    '참여 기업': ['79.9%', '미달 주의'],
    '현장실습 수료율': ['80.0%', '진행'],
    '지역 정주율': ['99.9%', '진행'],
    '지역 내 취업률': ['100.0%', '달성'],
    '비교과 이수율': ['80.0%', '진행'], // 79.95%를 반올림한 값. 화면의 숫자와 상태가 어긋나지 않는다
  })
})

test('KPI-07 달성률을 계산할 수 없으면 이유를 알려준다', async ({ page, as }) => {
  await as(PROJECT, '/industry')
  const facts = page.locator('section[aria-labelledby=goal]')
  for (const [path, why] of [
    ['INTERN_STUDENTS?year=2026', '목표값이 0이라 나눌 수 없습니다.'],
    ['WEIGHTED_EMP_RATE?year=2026', '목표를 정한 산식의 버전이 실적의 산식 버전 1과 달라 비교하지 않습니다.'],
    ['INTERN_STUDENT_RATE?year=2025', '실적을 계산할 수 없어 달성률도 없습니다.'],
  ] as const) {
    await page.goto(`/industry/${path}`)
    await expect(facts.locator('.help'), path).toHaveText(why)
    await expect(facts, path).toContainText('달성률–계산 불가')
  }
  await page.goto('/industry/INTERN_WEIGHTED_RATE?year=2026') // 목표가 없으면 비교하는 칸 자체가 없다
  await expect(page.locator('#value')).toBeVisible()
  await expect(facts).toHaveCount(0)
  await as(NURI, '/industry/EMP_RATE?year=2025')
  await expect(facts).toContainText('달성률–비공개')
  await expect(facts.locator('.help')).toHaveText('인원이 적어 실적을 숨겼으므로 달성률도 숨깁니다.')
  await expect(page.locator('section[aria-labelledby=value]')).not.toContainText('분자')
})

for (const user of [PROJECT, GAON])
  test(`KPI-08 미달 항목을 누르면 분자와 분모, 실행, 받은 파일까지 따라간다: ${user.subject}`, async ({ page, as }) => {
    const rows = await answers(1, 1)
    await as(user, '/industry')
    const risk = page.getByRole('row').filter({ hasText: '미달 주의' }).filter({ hasText: '현장실습 수료율' })
    await risk.getByRole('link').click()
    await expect(page).toHaveURL('/industry/INTERN_COMPLETION_RATE?year=2026')
    const want = rows.find((r) => r.code === 'INTERN_COMPLETION_RATE' && r.year === 2026)
    const value = page.locator('section[aria-labelledby=value]')
    await expect(value).toContainText(`수료한 실습${want.numerator}÷전체 실습${want.denominator}`)
    await expect(value).toContainText(text(want.code, want.value))
    await expect(page.locator('section[aria-labelledby=goal]')).toContainText(`달성률미달 주의${number(want.pct, 1)}%목표보다 ${gap(want)}`)
    await expect(page.locator('section[aria-labelledby=goal]')).toContainText('목표95.0%기준연도(2023년) 값40.0%')
    const same = rows.filter((r) => r.code === want.code && r.segment === '*').sort((a, b) => b.year - a.year)
    expect((await table(page, '연도별 실적 표')).slice(1)).toEqual(same.map((r) => [`${r.year}년${tag(r)}`, ...(r.target_state === 'NONE' ? ['–', '–', text(r.code, r.value), '–', '–', '–'] : line(r))]))

    // 실행 번호는 지금 보이는 게시에 쓴 것이고, 건수는 운영 이력과 같다
    const [release] = await sql(`select run_ids, to_char(industry_received_at at time zone 'Asia/Seoul', 'YYYY. FMMM. FMDD.') as received from svc.release join svc.published_university using (release_id) where release.university_id = 1`)
    const runs = await sql(`select run_id, source_code, to_char(as_of_date, 'YYYY-MM-DD') as day, read_count, valid_count, quarantined_count from svc.pipeline_run where run_id = any ($1) and source_code = any ($2) order by source_code`, [release.run_ids, ['HAKSA', 'INDUSTRY']])
    const shown = (await table(page, '이 값을 만든 원천 표')).slice(1)
    expect(shown.map(([source, use, run, day, , ...counts]) => [source, use, run, day, ...counts])).toEqual(
      runs.map((r, i) => [['학사', '산학협력 실적'][i], ['실적', '실적, 목표'][i], r.run_id, r.day, ...[r.read_count, r.valid_count, r.quarantined_count].map((n) => number(n))]),
    )
    await expect(page.locator('section[aria-labelledby=origin] .tip-box')).toContainText(`${release.received}`)
    // 격리 사유는 대학 관리자만 이어서 볼 수 있다
    const more = page.locator('section[aria-labelledby=origin]').getByRole('link')
    if (user === PROJECT) await expect(more).toHaveCount(0)
    else {
      await more.last().click()
      await expect(page).toHaveURL('/operations?day=2026-12-20')
      await expect(page.locator('main')).toContainText(runs[1].run_id)
    }
  })

test('KPI-08 취업으로 만든 지표는 목표의 원천인 산학협력 파일도 함께 보여준다', async ({ page, as }) => {
  await as(PROJECT, '/industry/LOCAL_SETTLE_RATE?year=2026')
  expect((await table(page, '이 값을 만든 원천 표')).slice(1).map((r) => r.slice(0, 2))).toEqual([['학사', '실적'], ['취업 등록', '실적'], ['산학협력 실적', '목표']])
  // 고른 연도에 목표가 없으면 쓰지 않은 원천이다
  await page.goto('/industry/LOCAL_SETTLE_RATE?year=2025')
  expect((await table(page, '이 값을 만든 원천 표')).slice(1).map((r) => r.slice(0, 2))).toEqual([['학사', '실적'], ['취업 등록', '실적']])
})

test('KPI-08 실행 기록이 지워진 게시는 기록이 없다고 알려준다', async ({ page, as }) => {
  const issuer = 'https://idp.example/old'
  await sql(`insert into svc.university values (20, 'OLD', '시험 오래된 대학교', 'KR-11')`)
  await sql(`insert into svc.release (release_id, university_id, as_of_date, run_ids, published_at) values ('OLD', 20, '2026-01-01', '{GONE}', now())`)
  await sql(`insert into svc.metric_value (release_id, university_id, metric_code, formula_version, ref_year, status, value, period_state) values ('OLD', 20, 'LOCAL_EMP_COUNT', 1, 2025, 'OK', 0, 'FINAL')`)
  await sql(`insert into svc.published_university (university_id, release_id, last_attempt_as_of, last_attempt_status, last_attempt_at) values (20, 'OLD', '2026-01-01', 'SUCCEEDED', now())`)
  await sql(`insert into svc.sso_config (issuer, university_id, client_id) values ($1, 20, 'web')`, [issuer])
  await sql(`insert into svc.user_account (university_id, issuer, subject, role) values (20, $1, 'PROJECT_STAFF', 'PROJECT_STAFF')`, [issuer])
  await as({ issuer, subject: 'PROJECT_STAFF' }, '/industry')
  await expect(page.locator('section[aria-labelledby=goals] .empty')).toHaveText('승인된 산학협력 실적 파일이 없어 목표와 비교할 수 없습니다.')
  await expect(page.locator('#interns')).toHaveCount(0)
  await page.getByRole('link', { name: '지역 내 취업자' }).click()
  await expect(page.locator('section[aria-labelledby=origin]')).toContainText('이 게시에 쓴 실행의 기록이 남아 있지 않습니다')
})

test('KPI-10 일반 취업률과 가중 취업률은 이름이 다르고, 가중 취업률에는 최대 70% 설명이 있다', async ({ page, as }) => {
  const rows = await answers(1, 1)
  expect([rows.some((r) => r.growth > 0), rows.some((r) => r.growth < 0)]).toEqual([true, true]) // 늘어난 것과 줄어든 것이 모두 있는 데이터
  const at = (code: string, segment = '*') => rows.find((r) => r.code === code && r.segment === segment && r.year === 2026)
  expect(at('EMP_RATE').value).not.toBe(at('WEIGHTED_EMP_RATE').value)
  await as(PROJECT, '/industry')
  await expect(page.getByRole('row').filter({ hasText: '사업용 가중 취업률' })).toContainText('최대 70%')
  await expect(page.locator('.terms')).toContainText('모두 지역 안에 취업해도 최대 70%이며, 취업률과 다른 값')
  // 참여 여부로 나눈 취업률은 효과라고 말하지 않는다
  const groups = [['현장실습 참여', at('EMP_RATE', 'INTERN')], ['현장실습 미참여', at('EMP_RATE', 'NO_INTERN')]] as const
  const shown = await table(page, '집단별 취업률 표')
  expect(shown[0]?.[1]).toBe(`취업률대학 전체 ${text('EMP_RATE', at('EMP_RATE').value)}`)
  expect(shown.slice(1).sort()).toEqual(groups.map(([name, r]) => [name, text('EMP_RATE', r.value), number(r.numerator), number(r.denominator)]).sort())
  await expect(page.locator('section[aria-labelledby=interns] .tip-box')).toContainText('두 집단의 차이이며 실습의 효과를 뜻하지 않습니다.')
  await page.goto('/industry/WEIGHTED_EMP_RATE')
  await expect(page.locator('h1')).toHaveText('사업용 가중 취업률최대 70%')
  await expect(page.locator('section[aria-labelledby=value] .tip-box')).toContainText('일반 취업률과 비교하지 않습니다')
})

test('없는 지표는 없는 주소이고, 없는 연도는 가장 최근 연도를 보여준다', async ({ request, page, as }) => {
  const headers = { cookie: `session=${await login(PROJECT)}` }
  for (const path of ['NONE', 'constructor', 'QUARANTINED_COUNT', 'company_count', "' or 1=1"]) expect((await request.get(`/industry/${encodeURIComponent(path)}`, { headers })).status(), path).toBe(404)
  await as(PROJECT, '/industry?year=1999')
  await expect(page.locator('.years a[aria-current]')).toHaveText('2026년')
  await page.goto('/industry/COMPANY_COUNT?year=1999')
  await expect(page.locator('#value .scope')).toHaveText('2026학년도')
})

// ── 참여 기업 ──

/** 화면과 다른 길로 읽은 협약 기업. 상태는 게시 기준일에서 다시 정한다 */
async function agreements(university: number) {
  const rows = await sql(
    `select c.company_key as key, c.name, c.sido_code as sido, c.agreement_from::text as starts, c.agreement_to::text as ends, r.as_of_date::text as day, (c.agreement_to - r.as_of_date)::int as days,
       (select count(*)::int from svc.internship i where (i.slot, i.university_id, i.company_key) = (c.slot, c.university_id, c.company_key)) as interns,
       (select count(*)::int from svc.internship i where (i.slot, i.university_id, i.company_key) = (c.slot, c.university_id, c.company_key) and status_code = 'COMPLETED') as completed
     from svc.company c join svc.published_state on active_slot = c.slot join svc.published_university p using (university_id) join svc.release r on r.release_id = p.release_id
     where c.university_id = $1 order by c.company_key collate "C"`,
    [university],
  )
  const state = (days: number | null) => (days === null ? '기한 없음' : days < 0 ? '협약 만료' : days <= 60 ? '만료 임박' : '협약 유효')
  return rows.map((r) => ({ ...r, state: state(r.days) }))
}
const PLACE: Record<string, string> = { 'KR-26': '부산', 'KR-11': '서울', 'KR-41': '경기', 'KR-50': '세종' }

for (const [id, user] of [[1, GAON], [1, PROJECT], [2, NURI], [2, { ...NURI, subject: 'PROJECT_STAFF' }]] as const)
  test(`참여 기업: 소속 대학의 협약 기업만 모든 쪽에 나오고, 실습 건수는 사업단 담당자에게만 보인다: ${user.issuer} ${user.subject}`, async ({ page, as }) => {
    const [rows, others] = [await agreements(id), await agreements(3 - id)]
    const staff = user.subject === 'PROJECT_STAFF'
    if (id === 1) expect([...new Set(rows.map((r) => r.state))].sort()).toEqual(['기한 없음', '만료 임박', '협약 만료', '협약 유효'])
    await as(user, '/industry')
    await page.getByRole('navigation', { name: '산학협력 화면' }).getByRole('link', { name: '참여 기업' }).click()
    await expect(page).toHaveURL('/industry/companies')
    await expect(page.locator('h1')).toHaveText('참여 기업')
    const count = (...states: string[]) => rows.filter((r) => states.includes(r.state)).length
    await expect(page.locator('.stats a')).toHaveText([/^전체 협약 기업/, /^협약 유효기한 없음 \d+개/, /^만료 임박60일 안/, /^협약 만료/])
    await expect(page.locator('.stats strong')).toHaveText([rows.length, count('협약 유효', '기한 없음'), count('만료 임박'), count('협약 만료')].map((n) => `${n}개`))
    const shown: string[][] = []
    for (let at = 1; ; at++) {
      const [head, ...lines] = await table(page, '참여 기업 목록 표')
      expect(head).toEqual(['기업번호', '기업명', '소재지', '협약 상태', '협약 시작일', '협약 종료일', ...(staff ? ['현장실습 건수', '수료 건수'] : [])])
      expect(lines.length).toBeLessThanOrEqual(25)
      shown.push(...lines)
      for (const other of others.filter((o) => !rows.some((r) => r.name === o.name))) await expect(page.locator('body')).not.toContainText(other.name)
      const next = page.getByRole('link', { name: '다음' })
      if (!(await next.count())) break
      await next.click()
      await expect(page.locator('#found')).toContainText(`가운데 ${at + 1}쪽`)
    }
    expect(shown).toEqual(rows.map((r) => [r.key, r.name, r.sido ? PLACE[r.sido] : '소재지 미상', r.state, r.starts, `${r.ends ?? '–'}${r.state === '만료 임박' ? `D-${r.days}` : ''}`, ...(staff ? [String(r.interns), String(r.completed)] : [])]))
    if (id === 1) expect(rows.some((r) => r.interns > r.completed && r.completed > 0)).toBe(true) // 두 건수를 바꿔 적으면 드러나는 데이터
  })

test('참여 기업: 이름과 번호, 소재지, 협약 상태로 찾고, 틀린 조건은 무시한다', async ({ page, as }) => {
  const rows = await agreements(1)
  await as(GAON, '/industry/companies')
  const search = page.getByRole('search')
  for (const [q, place, state, want] of [
    ['정밀000', '', '', rows.filter((r) => r.name.includes('정밀000'))],
    ['g-001', '', '', rows.filter((r) => r.key.startsWith('G-001'))], // 대문자와 소문자를 가리지 않는다
    ['', '서울', '협약 만료', rows.filter((r) => r.sido === 'KR-11' && r.state === '협약 만료')],
    ['', '부산', '협약 유효 (기한 없음 포함)', rows.filter((r) => r.sido === 'KR-26' && ['협약 유효', '기한 없음'].includes(r.state))],
    ['', '', '기한 없음', rows.filter((r) => r.state === '기한 없음')],
    ["%' or 1=1 --", '', '', []],
  ] as const) {
    await search.getByLabel('기업명 또는 기업번호').fill(q)
    await search.getByLabel('소재지').selectOption(place || '모든 지역')
    await search.getByLabel('협약 상태').selectOption(state || '모든 상태')
    await search.getByRole('button', { name: '찾기' }).click()
    await expect(page.locator('#found'), `${q} ${place} ${state}`).toContainText(`기업 ${want.length}개`)
    if (want.length) await expect.poll(async () => (await table(page, '참여 기업 목록 표')).slice(1).map((r) => r[0])).toEqual(want.map((r) => r.key).slice(0, 25))
    else await expect(page.locator('.empty')).toHaveText('조건에 맞는 기업이 없습니다.')
    await expect(page.locator('.stats strong').first()).toHaveText(`${rows.length}개`) // 위의 카드는 찾은 것과 상관없는 전체다
  }
  // 조건은 다음 쪽에도 이어진다
  await page.goto('/industry/companies?q=%EC%8B%9C%ED%97%98&state=NONE&sido=KR-99&page=99')
  await expect(page.locator('#found')).toHaveText('기업 30개 2쪽 가운데 2쪽')
  await page.getByRole('link', { name: '이전' }).click()
  await expect(page).toHaveURL(`/industry/companies?q=${encodeURIComponent('시험')}&page=1`)
})

test('참여 기업: 게시 전에는 없다고 알려주고, 볼 수 없는 역할에게는 기업의 이름이 없다', async ({ page, as }) => {
  await as({ issuer: 'demo:EMPTY', subject: 'UNIV_ADMIN' }, '/industry/companies')
  await expect(page.locator('.empty')).toContainText('아직 받은 협약 기업이 없습니다.')
  for (const user of [{ ...GAON, subject: 'CAREER_STAFF' }, { ...GAON, subject: 'PROFESSOR' }, { issuer: 'demo:PLATFORM', subject: 'DATA_OPERATOR' }]) {
    await as(user, '/industry/companies')
    await expect(page.locator('.empty')).toHaveText('이 화면은 사업단 담당자와 대학 관리자만 볼 수 있습니다.')
    await expect(page.locator('main')).not.toContainText('시험정밀')
  }
})

test('참여 기업: 기업과 실습 지표의 근거에서 기업 목록으로 이어진다', async ({ page, as }) => {
  await as(PROJECT, '/industry/COMPANY_COUNT')
  const link = page.getByRole('link', { name: '참여 기업 목록' })
  await link.click()
  await expect(page).toHaveURL('/industry/companies')
  await expect(page.locator('.subtabs [aria-current]')).toHaveText('참여 기업')
  for (const [code, n] of [['INTERN_STUDENTS', 1], ['INTERN_COMPLETION_RATE', 1], ['LOCAL_EMP_COUNT', 0]] as const) {
    await page.goto(`/industry/${code}`)
    await expect(link, code).toHaveCount(n)
  }
})

test('그래프는 표와 같은 값을 쓰고, 화면 낭독기에는 표만 읽어준다', async ({ page, as }) => {
  await as(PROJECT, '/industry/INTERN_COMPLETION_RATE?year=2026')
  const years = (await table(page, '연도별 실적 표')).slice(1).reverse()
  const values = (all: string[]) => all.filter((t) => /^[\d,.]+(%|개|명)$/.test(t) && !/^\d+%$/.test(t))
  await expect.poll(async () => values(await page.locator('section[aria-labelledby=by-year] svg text').allTextContents())).toEqual(years.map((r) => r[3]!))
  await page.goto('/dashboard')
  const shown = (await table(page, /^졸업연도별 취업률/)).slice(1).map((r) => r[1]!).filter((v) => v.endsWith('%'))
  await expect.poll(async () => values(await page.locator('section[aria-labelledby=trend] svg text').allTextContents()).sort()).toEqual(shown.sort())
  for (const path of ['/dashboard', '/industry', '/industry/INTERN_COMPLETION_RATE', '/industry/companies']) {
    await page.goto(path)
    expect(await page.locator('svg').evaluateAll((all) => all.filter((s) => !s.closest('[aria-hidden=true]')).length), path).toBe(0)
  }
})
