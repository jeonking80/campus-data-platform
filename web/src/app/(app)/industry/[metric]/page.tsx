import type { Metadata } from 'next'
import Link from 'next/link'
import { notFound } from 'next/navigation'
import { GoalGauge, YearGoalBars } from '@/components/charts'
import { IndustryNav } from '@/components/industry-nav'
import { Max } from '@/components/metric'
import { PageHead } from '@/components/page-head'
import { Level, ProgressTable } from '@/components/progress'
import { ReleaseStatus } from '@/components/release-status'
import { Table } from '@/components/table'
import { asCurrentUser } from '@/lib/current'
import { release, SOURCES } from '@/lib/dashboard'
import { achievement, growth, known, origin, origins, period, progress, reason, target } from '@/lib/industry'
import { amount, change, METRICS, PERIOD, PERIOD_HELP, show } from '@/lib/metrics'
import { COMPANIES, INDUSTRY, OPERATIONS, screens } from '@/lib/roles'

export const metadata: Metadata = { title: INDUSTRY.name }

const time = new Intl.DateTimeFormat('ko-KR', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Seoul' })
const count = (n: number | null) => (n === null ? '–' : n.toLocaleString('ko-KR'))

/** 지표 하나의 근거. 실적의 분자와 분모, 목표, 값을 만든 실행과 파일 */
export default async function Metric({ params, searchParams }: { params: Promise<{ metric: string }>; searchParams: Promise<{ year?: string | string[] }> }) {
  const code = (await params).metric
  const asked = Number((await searchParams).year)
  if (!known(code)) notFound()
  const { sources = [], formula } = origin(code) ?? {}
  const found = await asCurrentUser(async (db, user) => {
    if (!screens(user.role).includes(INDUSTRY)) return null
    const rows = (await progress(db)).filter((r) => r.metric_code === code && r.segment === '*')
    const row = rows.find((r) => r.ref_year === asked) ?? rows[0]
    // 목표는 어느 지표든 산학협력 파일에서 온다
    const needed = row && row.target_state !== 'NONE' && !sources.includes('INDUSTRY') ? [...sources, 'INDUSTRY'] : sources
    return { rows, row, status: await release(db), runs: await origins(db, needed), operations: screens(user.role).includes(OPERATIONS) }
  })
  if (!found?.status || !found.row) notFound()

  const { row } = found
  const shown = show(code, row)
  const metric = METRICS[code]
  const parts = 'parts' in metric && row.status === 'OK' ? metric.parts : null
  const goal = row.target_state !== 'NONE'
  const file = found.status.industryReceivedAt
  const facts = (items: [string, React.ReactNode][]) => (
    <dl className="facts pairs">
      {items.map(([name, value]) => (
        <div key={name}>
          <dt>{name}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  )
  return (
    <>
      <IndustryNav />
      <PageHead
        back={<Link href={`/industry?year=${row.ref_year}`}>{INDUSTRY.name}</Link>}
        title={
          <>
            {metric.name}
            <Max code={code} />
          </>
        }
        lead="실적이 어떤 자료에서 어떻게 계산됐는지 확인합니다."
      >
        {(code === 'COMPANY_COUNT' || code.startsWith('INTERN_')) && (
          <Link className="button" href={COMPANIES.href}>
            참여 기업 목록 보기
          </Link>
        )}
      </PageHead>
      <ReleaseStatus release={found.status} version={row.formula_version} />
      <section className="section-card" aria-labelledby="value">
        <h2 id="value">
          실적 <span className="scope">{period(code, row.ref_year)}</span>
          {row.period_state && PERIOD[row.period_state] && <span className="tag">{PERIOD[row.period_state]}</span>}
        </h2>
        {facts([
          ['실적', <strong key="v">{shown.text}</strong>],
          ...(parts ? ([[`${parts[0]} (분자)`, Number(row.numerator).toLocaleString('ko-KR')], [`${parts[1]} (분모)`, Number(row.denominator).toLocaleString('ko-KR')]] as [string, string][]) : []),
          ...(change(code, row) ? ([['전년 비교', change(code, row)?.replace('전년 비교 ', '')]] as [string, string][]) : []),
        ])}
        <p className="help">
          {formula}
          {row.period_state && PERIOD_HELP[row.period_state] && <> <br />{PERIOD_HELP[row.period_state]}</>}
        </p>
      </section>
      {goal && (
        <section className="section-card" aria-labelledby="goal">
          <h2 id="goal">목표와 비교</h2>
          <GoalGauge code={code} row={row} />
          {facts([
            ['목표', target(code, row)],
            ['달성률', achievement(row)],
            ['상태', <Level key="l" row={row} />],
            [row.base_year ? `기준연도(${row.base_year}년) 값` : '기준연도 값', row.base_value === null ? '–' : amount(code, row.base_value)],
            ['기준연도 대비', growth(code, row)],
          ])}
          <p className="help">{reason(row) ?? '달성률은 화면에 보이는 실적 ÷ 목표입니다.'}</p>
        </section>
      )}
      <section className="section-card" aria-labelledby="years">
        <h2 id="years">연도별 실적</h2>
        <YearGoalBars code={code} rows={found.rows} year={row.ref_year} />
        <ProgressTable name="연도별 실적" head="연도" rows={found.rows} title={(r) => `${r.ref_year}년`} />
      </section>
      <section className="section-card" aria-labelledby="origin">
        <h2 id="origin">이 값을 만든 원천</h2>
        {found.runs.length ? (
          <Table name="이 값을 만든 원천" head={['원천', '쓰임', '실행 번호', '기준일', '끝난 시각', '입력', '적재', '격리']}>
            {found.runs.map((r) => (
              <tr key={r.run_id}>
                <th scope="row">{SOURCES[r.source_code]}</th>
                <td>{[sources.includes(r.source_code) && '실적', goal && r.source_code === 'INDUSTRY' && '목표'].filter(Boolean).join(', ')}</td>
                <td>{r.run_id}</td>
                <td>{found.operations ? <Link href={`${OPERATIONS.href}?day=${r.day}`}>{r.day}</Link> : r.day}</td>
                <td>{r.ended_at ? time.format(r.ended_at) : '–'}</td>
                <td className="number">{count(r.read_count)}</td>
                <td className="number">{count(r.valid_count)}</td>
                <td className="number">{count(r.quarantined_count)}</td>
              </tr>
            ))}
          </Table>
        ) : (
          <p className="empty thin">이 게시에 쓴 실행의 기록이 남아 있지 않습니다. 실행 기록은 최근 90일만 보관합니다.</p>
        )}
        {found.runs.some((r) => r.source_code === 'INDUSTRY') && file && <p className="help">산학협력 실적은 {time.format(file)}에 받은 엑셀 파일입니다. 새 파일이 없는 날에는 마지막으로 승인한 파일을 그날의 학생 명단으로 다시 검사해 씁니다.</p>}
      </section>
    </>
  )
}
