'use client'

import { ArrowRight } from 'lucide-react'
import Link from 'next/link'
import { useState } from 'react'
import { cn } from '@/lib/cn'
import { METRICS, type MetricCode, Metrics, parts, PERIOD, PERIOD_HELP, type Row, show, versus } from '@/lib/metrics'
import { Spark, TrendChart } from './charts'
import { MetricTable, Rates } from './metric'
import { TipRow } from './tip'

export type Group = { id: string; name: string; scope: string; codes: MetricCode[] }

/** 핵심 지표 한 줄과 그래프 두 개. 지표를 누르면 두 그래프가 그 지표로 바뀐다
 *  students: 학과를 누르면 그 학과의 학생 목록으로 간다. basis: 계산 근거 화면을 볼 수 있다 */
export function Explorer({ rows, year, groups, students, basis }: { rows: Row[]; year: number; groups: Group[]; students: boolean; basis: boolean }) {
  const data = new Metrics(rows)
  const [picked, setPicked] = useState<MetricCode>('EMP_RATE')
  const all = groups.flatMap((g) => g.codes)
  const code = all.includes(picked) ? picked : all[0]!
  const group = groups.find((g) => g.codes.includes(code))!
  const { unit, name } = METRICS[code]
  const past = data.years.toReversed()
  const departments = data.scope.key === '*' ? data.departments([code], year) : [] // 교수에게는 견줄 다른 학과가 없다
  const point = (c: MetricCode, y: number) => {
    const row = data.row(c, y)
    return { year: y, value: row?.status === 'OK' ? Number(row.value) : null, note: PERIOD[row?.period_state ?? 'FINAL'] }
  }
  return (
    <>
      <div className={cn('grid gap-x-3 gap-y-4', groups.length > 2 ? 'xl:grid-cols-[3fr_3fr_2fr]' : 'xl:grid-cols-2')}>
        {groups.map((g) => {
          const state = data.row(g.codes[0]!, year)?.period_state ?? 'FINAL'
          return (
            <section key={g.id} className={g.id} aria-labelledby={g.id}>
              <div className="mb-1.5 flex min-h-6 items-center">
                <TipRow id={g.id} tip={PERIOD_HELP[state]}>
                  <h2 id={g.id} className="text-[13px]">
                    {g.name} <span className="ml-0.5 text-xs font-normal text-muted">{g.scope}</span>
                    {PERIOD[state] && <span className="tag">{PERIOD[state]}</span>}
                  </h2>
                </TipRow>
              </div>
              <div className={cn('grid gap-2 sm:gap-2.5', g.codes.length > 2 ? 'grid-cols-3' : 'grid-cols-2')}>
                {g.codes.map((c) => (
                  <Kpi key={c} code={c} row={data.row(c, year)} before={data.row(c, year - 1)} on={c === code} pick={() => setPicked(c)} values={past.filter((y) => y <= year).map((y) => point(c, y).value)} />
                ))}
              </div>
            </section>
          )
        })}
      </div>
      <div className="grid grid-cols-[minmax(0,1fr)] gap-3.5 lg:grid-cols-2">
        <section className="section-card" aria-labelledby="trend">
          <div className="card-head">
            <h2 id="trend">{name} 추이</h2>
            {basis && (
              <Link className="button ghost small -my-1" href={`/industry/${code}?year=${year}`} prefetch={false}>
                계산 근거
                <ArrowRight size={14} aria-hidden="true" />
              </Link>
            )}
          </div>
          <TrendChart main={code} series={group.codes.filter((c) => METRICS[c].unit === unit && (unit === '%' || c === code)).map((c) => ({ code: c, points: past.map((y) => point(c, y)) }))} />
        </section>
        <section className="section-card" aria-labelledby="compare">
          <div className="card-head">
            <h2 id="compare">{departments.length ? `학과별 ${name}` : `연도별 ${data.scope.key === '*' ? name : `${group.name} 지표`}`}</h2>
            <span className="scope">{departments.length ? `${year}년` : null}</span>
          </div>
          {departments.length ? (
            <Rates code={code} groups={departments.map((d) => ({ ...d, href: students ? `/students?department=${encodeURIComponent(d.key)}` : undefined }))} rowOf={(d) => data.row(code, year, d)} />
          ) : (
            <MetricTable
              head="연도"
              codes={data.scope.key === '*' ? [code] : group.codes}
              lines={data.years.map((y) => ({ key: String(y), name: `${y}년`, note: PERIOD[data.row(code, y)?.period_state ?? 'FINAL'], rowOf: (c) => data.row(c, y) }))}
            />
          )}
        </section>
      </div>
    </>
  )
}

function Kpi({ code, row, before, on, pick, values }: { code: MetricCode; row: Row | undefined; before: Row | undefined; on: boolean; pick: () => void; values: (number | null)[] }) {
  const { name } = METRICS[code]
  const shown = show(code, row)
  const last = versus(code, row, before)
  const made = parts(code, row)
  return (
    <article
      className={cn('tile relative rounded-xl border bg-surface px-2.5 pt-2.5 pb-3 transition-shadow sm:px-3.5 hover:shadow-pop', on ? 'border-brand shadow-[inset_0_0_0_1px_var(--brand)]' : 'border-line')}
      aria-label={name}
      data-hint={made ?? undefined}
    >
      <h3 className="text-[13px] font-medium text-muted">
        <button
          type="button"
          className="text-left after:absolute after:inset-0 after:rounded-xl focus-visible:outline-0 focus-visible:after:outline-2 focus-visible:after:outline-offset-2 focus-visible:after:outline-brand"
          aria-pressed={on}
          aria-describedby={made ? `made-${code}` : undefined}
          onClick={pick}
        >
          {name}
        </button>
      </h3>
      <p className={cn('mt-0.5 leading-8 tabular-nums', shown.kind === 'OK' ? 'text-xl font-bold tracking-tight sm:text-[23px]' : 'absent text-base font-semibold')}>{shown.text}</p>
      <p className={cn('min-h-[18px] text-[11px] whitespace-nowrap text-muted sm:text-xs', last?.trend)}>{last?.text}</p>
      <div className="mt-1.5">
        <Spark values={values} open={PERIOD[row?.period_state ?? 'FINAL'] ?? null} />
      </div>
      <span id={`made-${code}`} hidden>
        {made}
      </span>
    </article>
  )
}
