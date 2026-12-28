import type { Metadata } from 'next'
import Link from 'next/link'
import { notFound } from 'next/navigation'
import { YearBars } from '@/components/charts'
import { Max } from '@/components/metric'
import { PageHead } from '@/components/page-head'
import { Bullet, Level, ProgressTable } from '@/components/progress'
import { Table } from '@/components/table'
import { TipRow } from '@/components/tip'
import { asCurrentUser } from '@/lib/current'
import { release, SOURCES } from '@/lib/dashboard'
import { achievement, growth, known, origin, origins, period, progress, reason, remaining, target } from '@/lib/industry'
import { amount, METRICS, PERIOD, PERIOD_HELP, show, versus } from '@/lib/metrics'
import { COMPANIES, INDUSTRY, OPERATIONS, screens } from '@/lib/roles'

export async function generateMetadata({ params }: { params: Promise<{ metric: string }> }): Promise<Metadata> {
  const code = (await params).metric
  return { title: known(code) ? METRICS[code].name : INDUSTRY.name }
}

const time = new Intl.DateTimeFormat('ko-KR', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Seoul' })
const count = (n: number | null) => (n === null ? '–' : n.toLocaleString('ko-KR'))
const TERMS = [
  ['달성', '달성률 100% 이상. 이 서비스가 정한 기준이며 공식 평가 기준이 아님'],
  ['진행', '달성률 80% 이상 100% 미만'],
  ['미달 주의', '달성률 80% 미만'],
  ['기준연도 값', '산학협력 엑셀의 사업목표 시트에 적힌 값. 이 서비스가 원천으로 계산한 그해 실적과 다를 수 있음'],
  ['기준연도 대비', '사업을 시작한 해의 값에서 얼마나 늘거나 줄었는지. 괄호는 차이. 진행 중인 해는 아직 다 채운 값이 아님'],
  ['진행 중', PERIOD_HELP.IN_PROGRESS],
  ['잠정', PERIOD_HELP.PROVISIONAL],
] as const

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

  const { row, rows } = found
  const metric = METRICS[code]
  const shown = show(code, row)
  const last = versus(
    code,
    row,
    rows.find((r) => r.ref_year === row.ref_year - 1),
  )
  const parts = 'parts' in metric && row.status === 'OK' ? metric.parts : null
  const goal = row.target_state !== 'NONE'
  const file = found.status.industryReceivedAt
  const note = row.period_state && PERIOD[row.period_state]
  return (
    <>
      <PageHead
        back={{ href: `/industry?year=${row.ref_year}`, name: '성과 요약' }}
        title={
          <>
            {metric.name}
            <Max code={code} />
          </>
        }
        release={found.status}
        version={row.formula_version}
        terms={TERMS}
      >
        {(code === 'COMPANY_COUNT' || code.startsWith('INTERN_')) && (
          <Link className="button small" href={COMPANIES.href}>
            참여 기업 목록
          </Link>
        )}
        <nav className="years" aria-label="연도">
          {rows.map((r) => (
            <Link key={r.ref_year} href={`/industry/${code}?year=${r.ref_year}`} scroll={false} aria-current={r === row ? 'page' : undefined}>
              {r.ref_year}년
            </Link>
          ))}
        </nav>
      </PageHead>
      <div className="grid grid-cols-[minmax(0,1fr)] gap-3.5 lg:grid-cols-[minmax(0,5fr)_minmax(0,8fr)]">
        <div className="grid gap-3.5">
          <section className="section-card" aria-labelledby="value">
            <TipRow
              id="value"
              tip={
                <>
                  <strong>계산 방법</strong>
                  <br />
                  {formula}
                </>
              }
            >
              <h2 id="value">
                실적 <span className="scope">{period(code, row.ref_year)}</span>
                {note && (
                  <span className="tag" data-term={note}>
                    {note}
                  </span>
                )}
              </h2>
            </TipRow>
            <p className="flex flex-wrap items-baseline gap-x-3">
              <strong className={shown.kind === 'OK' ? 'text-[34px] leading-12 font-bold tracking-tight tabular-nums' : 'absent text-2xl leading-12'}>{shown.text}</strong>
              {last && <span className={`text-[13px] text-muted ${last.trend}`}>{last.text}</span>}
            </p>
            {parts && (
              <dl className="mt-1 grid grid-cols-[1fr_auto_1fr] items-center gap-3 rounded-lg bg-sunken px-4 py-2.5">
                <Part name={parts[0]} value={row.numerator} />
                <span className="text-lg text-muted" aria-hidden="true">
                  ÷
                </span>
                <Part name={parts[1]} value={row.denominator} />
              </dl>
            )}
          </section>
          {goal && (
            <section className="section-card" aria-labelledby="goal">
              <div className="flex items-center justify-between gap-3">
                <h2 id="goal">달성률</h2>
                <Level row={row} />
              </div>
              <p className="flex flex-wrap items-baseline gap-x-3">
                <strong className={row.achievement_status === 'OK' ? 'text-[26px] leading-10 font-bold tracking-tight tabular-nums' : 'absent text-xl leading-10'}>{achievement(row)}</strong>
                {remaining(code, row) && <span className="text-[13px] text-muted">목표보다 {remaining(code, row)}</span>}
              </p>
              {reason(row) ? (
                <p className="help text-[13px] text-muted">{reason(row)}</p>
              ) : (
                <div className="mt-2 mb-4">
                  <Bullet row={row} tall />
                  <p className="relative mt-1.5 h-4 text-[11px] text-muted" aria-hidden="true">
                    {[80, 100].map((n) => (
                      <span key={n} className="absolute -translate-x-1/2" style={{ left: `${(n / 150) * 100}%` }}>
                        {n}%
                      </span>
                    ))}
                  </p>
                </div>
              )}
              <dl className="facts pairs mt-3">
                <div>
                  <dt>목표</dt>
                  <dd>{target(code, row)}</dd>
                </div>
                <div>
                  <dt>
                    <span data-term="기준연도 값">{row.base_year ? `기준연도(${row.base_year}년) 값` : '기준연도 값'}</span>
                  </dt>
                  <dd>{row.base_value === null ? '–' : amount(code, row.base_value)}</dd>
                </div>
                <div>
                  <dt>기준연도 대비</dt>
                  <dd>{growth(code, row)}</dd>
                </div>
              </dl>
            </section>
          )}
        </div>
        <section className="section-card flex flex-col" aria-labelledby="by-year">
          <div className="card-head">
            <h2 id="by-year">연도별 실적과 목표</h2>
          </div>
          <YearBars
            code={code}
            year={row.ref_year}
            to={`/industry/${code}`}
            bars={rows
              .toReversed()
              .map((r) => ({ year: r.ref_year, value: r.status === 'OK' ? Number(r.value) : null, target: r.target_value === null || r.target_state !== 'SET' ? null : Number(r.target_value), note: PERIOD[r.period_state ?? 'FINAL'] }))}
          />
        </section>
      </div>
      <section className="section-card" aria-labelledby="years">
        <h2 id="years" className="mb-3">
          연도별 실적
        </h2>
        <ProgressTable name="연도별 실적" head="연도" rows={rows} />
      </section>
      <section className="section-card" aria-labelledby="origin">
        <div className="card-head">
          <TipRow
            id="origin"
            tip={
              found.runs.some((r) => r.source_code === 'INDUSTRY') && file ? `산학협력 실적은 ${time.format(file)}에 받은 엑셀 파일입니다. 새 파일이 없는 날에는 마지막으로 승인한 파일을 그날의 학생 명단으로 다시 검사해 씁니다.` : undefined
            }
          >
            <h2 id="origin">이 값을 만든 원천</h2>
          </TipRow>
        </div>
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
      </section>
    </>
  )
}

const Part = ({ name, value }: { name: string; value: string | null }) => (
  <div>
    <dt className="text-xs text-muted">{name}</dt>
    <dd className="text-base font-semibold tabular-nums">{Number(value).toLocaleString('ko-KR')}</dd>
  </div>
)
