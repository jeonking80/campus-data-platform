import { expect, GAON, NURI, OPERATOR, PLATFORM, sql, table, test } from './help'

const SOURCES = { HAKSA: '학사', HAKSA_GRADE: '성적', LMS: 'LMS', LMS_ENROLL: 'LMS 이수·비교과', EMPLOYMENT: '취업 등록', INDUSTRY: '산학협력 실적' }
const NAMES = { 1: '가온대학교', 2: '누리대학교' } as const
const count = (text: string | undefined) => Number(text?.replaceAll(',', ''))
const format = (n: number | null) => (n === null ? '–' : n.toLocaleString('en-US'))

/** 화면에 나와야 할 실행의 줄. 실행 번호로 찾는다 */
async function expected(university: number, day: string) {
  const rows = await sql(
    `select r.*, r.run_id = any (l.run_ids) as published, extract(epoch from date_trunc('second', ended_at - started_at + interval '0.5 s'))::int as seconds,
       to_char(started_at at time zone 'Asia/Seoul', 'FMMM. FMDD. HH24:MI:SS') as started, (select count(*)::int from svc.quarantine_item q where q.run_id = r.run_id) as listed
     from svc.pipeline_run r join svc.published_university using (university_id) join svc.release l using (release_id) where r.university_id = $1 and r.as_of_date = $2`,
    [university, day],
  )
  return new Map(rows.map((r) => [r.run_id, r]))
}

for (const [user, universities] of [[OPERATOR, [1, 2]], [GAON, [1]], [NURI, [2]]] as const)
  test(`WEB-04 ${user.issuer}: 실행마다 건수가 서비스 DB와 같고 입력 = 적재 + 격리 + 다시 읽은 중복`, async ({ page, as }) => {
    await as(user)
    for (const day of ['2026-12-20', '2026-12-19', '2026-12-18']) {
      await page.goto(`/operations?day=${day}`)
      await expect(page.getByRole('region', { name: /실행 기록 표$/, includeHidden: true })).toHaveCount(universities.length)
      const many = universities.length > 1
      const first = (await table(page, '원천별 상태 표')).slice(1).map((r) => (many ? r : [NAMES[universities[0]], ...r]))
      for (const id of universities) {
        const runs = await expected(id, day)
        const all = (await table(page, `${NAMES[id]} 실행 기록 표`)).slice(1)
        expect(all.map((r) => r.at(-1)).sort()).toEqual([...runs.keys()].sort())
        // 첫 화면의 표에는 원천마다 그날의 마지막 실행 하나만 있다
        const shown = first.filter((r) => r[0] === NAMES[id])
        expect(shown).toHaveLength(new Set([...runs.values()].map((r) => r.source_code)).size)
        for (const source of Object.keys(SOURCES)) {
          const own = [...runs.values()].filter((r) => r.source_code === source).sort((a, b) => b.started_at - a.started_at || (b.run_id > a.run_id ? 1 : -1))
          const last = own[0]
          if (last) expect(shown.find((r) => r[1] === SOURCES[source as keyof typeof SOURCES])?.slice(3)).toEqual([format(last.valid_count), format(last.quarantined_count), all.find((r) => r.at(-1) === last.run_id)?.[7]])
        }
        for (const cells of all) {
          const [name, status, read, valid, quarantined, reread, balance, carried, started, seconds, run] = cells
          const r = runs.get(run)
          expect(name).toBe(SOURCES[r.source_code as keyof typeof SOURCES] + (r.published ? '게시에 사용' : ''))
          expect(status).toBe({ ACCEPTED: '승인', BLOCKED: '중단: 기준 초과, 승인 필요', FAILED: '실패: 원천에 접속하지 못함' }[r.status as string])
          expect([read, valid, quarantined, reread]).toEqual([r.read_count, r.valid_count, r.quarantined_count, r.reread_count].map(format))
          expect(started).toBe(r.started)
          expect(seconds).toBe(r.seconds < 60 ? `${r.seconds}초` : `${Math.floor(r.seconds / 60)}분 ${r.seconds % 60}초`)
          if (r.read_count === null) expect([balance, carried]).toEqual(['–', '–'])
          else {
            expect(count(read)).toBe(count(valid) + count(quarantined) + count(reread))
            expect(balance).toBe('맞음')
            // 격리 목록을 올린 실행만 셈할 수 있다. 원천마다 마지막으로 검증한 실행은 모두 올라와 있다
            if (r.quarantine_listed) expect(count(carried)).toBe(r.listed - r.quarantined_count)
            else expect(carried).toBe('–')
            const [last] = [...runs.values()].filter((o) => o.source_code === r.source_code && o.read_count !== null).sort((a, b) => b.started_at - a.started_at)
            if (last === r && !(id === 2 && day === '2026-12-18' && r.source_code === 'HAKSA_GRADE')) expect(count(carried)).toBeGreaterThanOrEqual(0)
          }
        }
      }
    }
  })

test('WEB-04 어제부터 격리 중인 행, 다시 읽은 중복, 나중에 실패한 실행을 보여준다', async ({ page, as }) => {
  await as(OPERATOR, '/operations')
  const rows = (await table(page, '가온대학교 실행 기록 표')).map((r) => r.slice(0, 8).join('|'))
  expect(rows.find((r) => r.startsWith('성적'))).toMatch(/\|2\|7\|맞음\|1$/)
  expect(rows).toContain('취업 등록|실패: 원천에 접속하지 못함|–|–|–|–|–|–')
  expect(rows.find((r) => r.startsWith('산학협력 실적|중단'))).toContain('|1,234|1,200|34|0|맞음|')
  await page.goto('/operations?day=2026-12-19')
  // 걸린 시간과 실행 번호는 첫 화면에 두지 않고 '실행 기록 전체'에만 있다
  await expect(page.getByRole('columnheader', { name: '걸린 시간' })).toHaveCount(0)
  await page.getByRole('tab', { name: '실행 기록 전체' }).click()
  await expect(page.getByRole('region', { name: '가온대학교 실행 기록 표' })).toBeVisible()
  await expect(page.getByRole('columnheader', { name: '걸린 시간' })).toHaveCount(2)
})

test('WEB-04 취업 등록은 조사연도별로도 맞고, 기록이 없으면 0이 아니라 기록 없음이다', async ({ page, as }) => {
  await as(OPERATOR, '/operations')
  const [, ...lines] = await table(page, '취업 등록의 조사연도별 건수 표')
  const rows = await sql(
    `select university_id as id, survey_year as year, y.read_count as r, y.valid_count as v, y.quarantined_count as q, y.reread_count as d from svc.pipeline_year_count y join svc.pipeline_run using (run_id, university_id)
     where as_of_date = '2026-12-20' order by 1, 2 desc nulls last`,
  )
  expect(rows).toHaveLength(3)
  const line = (name: string, r: any) => [name, r.year ? `${r.year}년` : '알 수 없음', ...[r.r, r.v, r.q, r.d].map(format), '맞음']
  const [gaon, unknown, nuri] = rows
  const all = { year: 2026, r: gaon.r + nuri.r, v: gaon.v + nuri.v, q: gaon.q + nuri.q, d: 0 }
  expect(lines).toEqual([line('가온대학교', gaon), line('가온대학교', unknown), line('누리대학교', nuri), line('모든 대학', all), line('모든 대학', unknown)])
  expect(unknown).toMatchObject({ year: null, r: 4, q: 4 })

  await page.goto('/operations?day=2026-12-19')
  const before = await table(page, '취업 등록의 조사연도별 건수 표')
  expect(before.at(-1)).toEqual(['누리대학교', '기록 없음'])
  expect(before.flat()).not.toContain('모든 대학')
})

test('격리 사유의 합이 실행의 격리 건수와 같고, 원래 값은 보이지 않는다', async ({ page, as }) => {
  await as(GAON, '/operations')
  const [, ...reasons] = await table(page, '격리 사유 표')
  expect(reasons).toEqual([
    ['취업 등록', '–', '똑같은 중복', '원인', '3'],
    ['성적', 'SCORE', '범위를 벗어남', '원인', '3'],
    ['취업 등록', 'STUDENT_NO', '없는 학번', '원인', '1'],
    ['현장실습', '–', '연결할 행이 격리됨', '파생', '34'],
  ])
  await page.goto('/operations?day=2026-12-19')
  const total = (await table(page, '격리 사유 표')).slice(1).reduce((n, r) => n + count(r.at(-1)), 0)
  const checked = (await table(page, '원천별 상태 표')).slice(1)
  expect(total).toBe(checked.reduce((n, r) => n + count(r[3]) + count(r[4]), 0))
  expect(total).toBe(111)
  const items = (await table(page, '격리한 행 표')).slice(1)
  expect(items).toHaveLength(100)
  await expect(page.getByRole('tabpanel', { name: '격리한 행' })).toContainText('전체 111행 가운데 100행')
  // 원인을 먼저 보여준다
  expect(items.slice(0, 6).map((r) => r[3])).not.toContain('연결할 행이 격리됨')
  expect(await page.content()).not.toContain('2022010001')
})

test('게시하지 않고 지나간 날과 게시한 뒤 다시 처리한 날도 격리 목록이 있다', async ({ page, as }) => {
  for (const day of ['2026-12-19', '2026-12-18']) {
    await as(GAON, `/operations?day=${day}`)
    const runs = (await table(page, '원천별 상태 표')).slice(1).map((r) => [r[0], r[3], r[4]])
    expect(runs).toEqual([['학사', '0', '0'], ['성적', '2', '0'], ['LMS', '0', '0'], ['LMS 이수·비교과', '0', '0'], ['취업 등록', '4', '0'], ['산학협력 실적', '105', '0']])
    expect((await table(page, '격리 사유 표')).slice(1).map((r) => r.at(-1))).toEqual(['3', '2', '1', '105'])
    await expect(page.locator('.empty')).toHaveCount(0)
  }
})

test('격리 목록이 없으면 격리된 행이 없다고 하지 않고 원천을 알린다', async ({ page, as }) => {
  await as(NURI, '/operations?day=2026-12-18')
  await expect(page.locator('.empty')).toHaveText('격리 목록을 아직 올리지 못한 원천이 있습니다: 누리대학교 성적')
  await as(OPERATOR, '/operations?day=2026-12-18')
  await expect(page.locator('.empty')).toHaveText('격리 목록을 아직 올리지 못한 원천이 있습니다: 누리대학교 성적')
  await expect(page.getByRole('region', { name: '격리 사유 표' })).toBeVisible()
})

test('모든 대학의 원인을 먼저 보여주고, 행이 적으면 전체 수만 적는다', async ({ page, as }) => {
  await as(OPERATOR, '/operations?day=2026-12-19')
  const items = (await table(page, '격리한 행 표')).slice(1)
  expect(items).toHaveLength(100)
  expect(items.filter((r) => r[0] === '누리대학교')).toHaveLength(2)
  await as(NURI, '/operations?day=2026-12-19')
  await expect(page.getByRole('tabpanel', { name: '격리한 행' })).toHaveText(/전체 2행$/)
})

test('게시 상태에 대학마다 보이는 기준일과 실패한 원천이 있다', async ({ page, as }) => {
  await as(OPERATOR, '/operations')
  const rows = (await table(page, '게시 상태 표')).slice(1).map(([name, day, , attempt, result]) => [name, day, attempt, result])
  expect(rows.filter((r) => !r[0]!.startsWith('시험 '))).toEqual([ // 함께 실행 중인 관리 화면 시험이 등록한 대학
    ['가온대학교', '2026-12-20', '2026-12-20 기준', '게시함'],
    ['누리대학교', '2026-12-19', '2026-12-20 기준', '갱신 실패: LMS'],
    ['게시 전 대학교', '데이터 없음', '–', '게시한 적 없음'],
    ['첫 게시 실패 대학교', '데이터 없음', '2026-12-20 기준', '갱신 실패: 학사'],
  ])
})

test('운영 화면은 대학 관리자와 데이터 운영자만 보고, 대학 관리자는 소속 대학만 본다', async ({ page, as }) => {
  const menu = page.getByRole('navigation', { name: '주 메뉴' }).getByRole('link')
  await as(GAON, '/operations')
  await expect(menu).toHaveText(['통합 대시보드', '산학협력 성과', '데이터 운영', 'AI 분석', '시스템 관리'])
  await expect(menu.nth(2)).toHaveAttribute('aria-current', 'page')
  expect(await page.content()).not.toContain('누리대학교')
  await as(OPERATOR, '/dashboard')
  await expect(page).toHaveURL('/operations')
  await expect(menu).toHaveText(['데이터 운영'])
  for (const subject of ['CAREER_STAFF', 'PROJECT_STAFF']) {
    await as({ ...GAON, subject }, '/operations')
    await expect(page.locator('.empty')).toHaveText('이 화면은 대학 관리자와 데이터 운영자만 볼 수 있습니다.')
    await expect(page.locator('table')).toHaveCount(0)
    await expect(menu).toHaveText(['통합 대시보드', ...(subject === 'PROJECT_STAFF' ? ['산학협력 성과'] : []), '학생 관리', 'AI 분석'])
  }
  await as(PLATFORM, '/dashboard')
  await expect(page).toHaveURL('/admin/universities')
  await expect(menu).toHaveText(['시스템 관리'])
  await as(PLATFORM, '/operations')
  await expect(page.locator('.empty')).toContainText('볼 수 있습니다')
  await as({ issuer: 'demo:EMPTY', subject: 'UNIV_ADMIN' }, '/operations')
  await expect(page.locator('.empty')).toContainText('실행 이력이 없습니다')
})

test('없는 기준일을 주면 가장 최근 기준일을 보여준다', async ({ page, as }) => {
  for (const day of ['2026-01-01', "' or 1=1", '2026-12-19&day=2026-12-20']) {
    await as(GAON, `/operations?day=${encodeURI(day)}`)
    await expect(page.getByRole('navigation', { name: '기준일' }).locator('[aria-current]')).toHaveText('2026-12-20')
  }
})
