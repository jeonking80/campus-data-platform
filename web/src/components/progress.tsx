'use client'

import Link from 'next/link'
import { type ReactNode, useState } from 'react'
import { Badge } from '@/components/badge'
import { Max } from '@/components/metric'
import { Table } from '@/components/table'
import { cn } from '@/lib/cn'
import { achievement, growth, LEVEL_TONE, LEVELS, period, type Progress, remaining, target } from '@/lib/industry'
import { METRICS, type MetricCode, PERIOD, show } from '@/lib/metrics'

export function Level({ row }: { row: Progress }) {
  return row.achievement_level ? (
    <Badge tone={LEVEL_TONE[row.achievement_level]} term={LEVELS[row.achievement_level]}>
      {LEVELS[row.achievement_level]}
    </Badge>
  ) : (
    <span className="absent">–</span>
  )
}

/** 달성률의 막대. 자의 끝은 150%이고, 80%와 100%에 금이 있다 */
export function Bullet({ row, tall }: { row: Progress; tall?: boolean }) {
  if (!row.achievement_level) return null
  const at = (n: number) => `${(Math.min(150, n) / 150) * 100}%`
  return (
    <span className={cn('relative block w-full rounded-full bg-mute-soft', tall ? 'h-3' : 'h-2', LEVEL_TONE[row.achievement_level])} aria-hidden="true">
      <span className="absolute inset-y-0 left-0 rounded-full bg-tone-mark" style={{ width: at(Number(row.achievement_pct)) }} />
      {[80, 100].map((n) => (
        <span key={n} className={cn('absolute -inset-y-1 border-l', n === 100 ? 'border-ink' : 'border-dashed border-edge')} style={{ left: at(n) }} />
      ))}
    </span>
  )
}

/** 목표, 실적, 달성률. 줄은 지표나 연도이고, 누르면 근거로 간다. 좁은 화면에서 먼저 보이도록 상태와 달성률을 앞에 둔다 */
export function ProgressTable({ name, head, rows }: { name: string; head: '지표' | '연도'; rows: Progress[] }) {
  const all = head === '지표'
  return (
    <Table name={name} head={[head, '상태', '달성률', '실적', '목표', '목표까지', ...(all ? ['대상'] : []), '기준연도 대비']} terms={['기준연도 대비']} numbers={['목표까지']}>
      {rows.map((row) => {
        const code = row.metric_code as MetricCode
        const [value, rate, gap] = [show(code, row), achievement(row), remaining(code, row)]
        const note = row.period_state && PERIOD[row.period_state]
        const tag = note && (
          <span className="tag" data-term={note}>
            {note}
          </span>
        )
        return (
          <tr key={`${code}${row.ref_year}`}>
            <th scope="row">
              <Link href={`/industry/${code}?year=${row.ref_year}`} scroll={all} prefetch={false}>
                {all ? METRICS[code].name : `${row.ref_year}년`}
              </Link>
              {all ? <Max code={code} /> : tag}
            </th>
            <td>
              <Level row={row} />
            </td>
            <td className={row.achievement_status === 'OK' ? 'number' : 'number absent'} data-sort={row.achievement_status === 'OK' ? (rate ?? '') : ''}>
              <span className="flex items-center justify-end gap-3">
                {row.achievement_level && (
                  <span className="hidden w-full min-w-24 sm:block">
                    <Bullet row={row} />
                  </span>
                )}
                <span className="min-w-13 font-semibold">{rate ?? '–'}</span>
              </span>
            </td>
            <td className={value.kind === 'OK' ? 'number' : 'number absent'}>{value.text}</td>
            <td className="number">{target(code, row)}</td>
            <td className={gap ? 'number' : 'number absent'} data-sort={row.achievement_status === 'OK' ? (Number(row.value) - Number(row.target_value)).toFixed(1) : ''}>
              {gap ?? '–'}
            </td>
            {all && (
              <td>
                {period(code, row.ref_year)}
                {tag}
              </td>
            )}
            <td className={row.growth_status === 'OK' ? undefined : 'absent'} data-sort={row.growth_status === 'OK' ? (row.growth_pct ?? '') : ''}>
              {all && row.base_year && row.growth_status === 'OK' && <span className="text-muted">{row.base_year}년보다 </span>}
              {growth(code, row) ?? '–'}
            </td>
          </tr>
        )
      })}
    </Table>
  )
}

/** 상태마다 몇 건인지 보여주는 단추. 누르면 표에 그 상태의 지표만 남는다 */
export function Goals({ rows, children }: { rows: Progress[]; children?: ReactNode }) {
  const [only, setOnly] = useState<string | null>(null)
  const unknown = rows.filter((r) => !r.achievement_level).length
  const choices = [
    { key: null, name: '전체 지표', tone: 'mute', count: rows.length },
    ...Object.entries(LEVELS).map(([key, name]) => ({ key, name, tone: LEVEL_TONE[key as keyof typeof LEVELS], count: rows.filter((r) => r.achievement_level === key).length })),
    ...(unknown ? [{ key: '', name: '달성률 없음', tone: 'mute', count: unknown }] : []),
  ]
  const shown = rows.filter((r) => only === null || (r.achievement_level ?? '') === only).toSorted((a, b) => Number(a.achievement_pct ?? Infinity) - Number(b.achievement_pct ?? Infinity))
  return (
    <>
      <div className="counts grid grid-cols-2 gap-2.5 sm:auto-cols-fr sm:grid-flow-col sm:grid-cols-none" role="group" aria-label="상태로 고르기">
        {choices.map(({ key, name, tone, count }) => (
          <button
            key={name}
            type="button"
            aria-pressed={only === key}
            onClick={() => setOnly(only === key ? null : key)}
            className={cn(
              'flex items-center justify-between gap-2 rounded-xl border border-line bg-surface px-4 py-2.5 text-left transition-shadow hover:shadow-pop aria-pressed:border-brand aria-pressed:shadow-[inset_0_0_0_1px_var(--brand)]',
              tone,
              key === null && choices.length % 2 && 'col-span-2 sm:col-span-1', // 좁은 화면에서 홀수 개면 첫 칸을 한 줄로
            )}
          >
            <span className="inline-flex items-center gap-2 text-[13px] text-muted">
              {key !== null && <span className="size-2 rounded-full bg-tone-mark" aria-hidden="true" />}
              {name}
            </span>
            <span className={cn('text-xl font-bold tabular-nums', key && count > 0 && 'text-tone')}>{count}개</span>
          </button>
        ))}
      </div>
      <section className="section-card" aria-labelledby="goals">
        {children}
        {shown.length ? <ProgressTable name="목표 대비 실적" head="지표" rows={shown} /> : <p className="empty thin">이 상태의 지표가 없습니다.</p>}
      </section>
    </>
  )
}
