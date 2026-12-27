import Link from 'next/link'
import { Badge } from '@/components/badge'
import { LEVEL_TONE } from '@/components/charts'
import { Max, trend } from '@/components/metric'
import { Table } from '@/components/table'
import { achievement, growth, LEVELS, period, type Progress, target } from '@/lib/industry'
import { METRICS, type MetricCode, PERIOD, show } from '@/lib/metrics'

export function Level({ row }: { row: Progress }) {
  return row.achievement_level ? <Badge tone={LEVEL_TONE[row.achievement_level]}>{LEVELS[row.achievement_level]}</Badge> : <span className="absent">–</span>
}

/** 목표, 실적, 달성률. 줄은 지표나 연도이고, 누르면 근거로 간다. 좁은 화면에서 먼저 보이도록 상태와 달성률을 앞에 둔다 */
export function ProgressTable({ name, head, rows, title }: { name: string; head: string; rows: Progress[]; title: (row: Progress) => string }) {
  return (
    <Table name={name} head={[head, '상태', '달성률', '실적', '목표', ...(head === '지표' ? ['대상'] : []), '기준연도 대비']}>
      {rows.map((row) => {
        const code = row.metric_code as MetricCode
        const [value, rate] = [show(code, row), achievement(row)]
        const note = row.period_state && PERIOD[row.period_state]
        return (
          <tr key={`${code}${row.ref_year}`}>
            <th scope="row">
              <Link href={`/industry/${code}?year=${row.ref_year}`}>{title(row)}</Link>
              {head === '지표' ? <Max code={code} /> : note && <span className="tag">{note}</span>}
            </th>
            <td>
              <Level row={row} />
            </td>
            <td className={row.achievement_status === 'OK' ? 'number' : 'number absent'}>
              {row.achievement_level && (
                <span className={`mini-track ${LEVEL_TONE[row.achievement_level]}`} aria-hidden="true">
                  <span className="fill" style={{ width: `${Math.min(100, Number(row.achievement_pct))}%` }} />
                </span>
              )}
              {rate ?? '–'}
            </td>
            <td className={value.kind === 'OK' ? 'number' : 'number absent'}>{value.text}</td>
            <td className="number">{target(code, row)}</td>
            {head === '지표' && (
              <td>
                {period(code, row.ref_year)}
                {note && <span className="tag">{note}</span>}
              </td>
            )}
            <td className={row.growth_status === 'OK' ? trend(row.growth_diff) : 'absent'}>
              {row.base_year && row.growth_status === 'OK' && `${row.base_year}년보다 `}
              {growth(code, row) ?? '–'}
            </td>
          </tr>
        )
      })}
    </Table>
  )
}

export const nameOf = (row: Progress) => METRICS[row.metric_code as MetricCode].name
