import { type Progress, target } from '@/lib/industry'
import { METRICS, type MetricCode, percent, PERIOD, type Row, show } from '@/lib/metrics'

/** 서버에서 그리는 SVG. 아래의 표와 같은 값이므로 화면 낭독기에는 표만 읽어준다. 색은 globals.css의 --s1~3과 상태의 색 */

/** 지표의 색은 순서가 아니라 지표를 따라간다. 볼 수 있는 지표가 적은 교수에게도 같은 색이다 */
const SERIES: Partial<Record<MetricCode, string>> = { EMP_RATE: 's1', EMP_INFO_RATE: 's2', LOCAL_SETTLE_RATE: 's3' }
const GAP = 16

/** 같은 해의 이름표가 겹치지 않게 위아래로 벌린다. 순서는 값의 순서 그대로이고 [top, bottom]을 벗어나지 않는다 */
export function spread(wanted: number[], top: number, bottom: number): number[] {
  const order = wanted.map((_, i) => i).sort((a, b) => wanted[a]! - wanted[b]!)
  const placed = [...wanted]
  order.forEach((i, n) => (placed[i] = Math.max(wanted[i]!, n ? placed[order[n - 1]!]! + GAP : top)))
  order.toReversed().forEach((i, n) => (placed[i] = Math.min(placed[i]!, n ? placed[order[order.length - n]!]! - GAP : bottom)))
  return placed
}

type Point = { year: number; value: number | null; note: string | null }

/** 비율 지표의 연도별 흐름. 값이 있는 해가 둘보다 적으면 그리지 않는다 */
export function TrendChart({ codes, years, rowOf }: { codes: MetricCode[]; years: number[]; rowOf: (code: MetricCode, year: number) => Row | undefined }) {
  const series = codes.map((code) => ({
    code,
    points: years.toSorted((a, b) => a - b).map((year): Point => {
      const row = rowOf(code, year)
      return { year, value: row?.status === 'OK' ? Number(row.value) : null, note: PERIOD[row?.period_state ?? 'FINAL'] }
    }),
  }))
  const shown = (series[0]?.points ?? []).map((p) => p.year).filter((_, i) => series.some((s) => s.points[i]!.value !== null))
  if (shown.length < 2) return null
  const drawn = series.map((s) => ({ ...s, points: s.points.filter((p) => shown.includes(p.year)) }))
  return (
    <div className="chart" aria-hidden="true">
      <ul className="legend">
        {drawn.map((s) => (
          <li key={s.code} className={SERIES[s.code]}>
            {METRICS[s.code].name}
          </li>
        ))}
      </ul>
      {/* 글자가 줄어들지 않도록 넓은 화면과 좁은 화면의 것을 따로 그린다 */}
      <Trend series={drawn} width={960} height={300} />
      <Trend series={drawn} width={330} height={300} narrow />
    </div>
  )
}

function Trend({ series, width, height, narrow }: { series: { code: MetricCode; points: Point[] }[]; width: number; height: number; narrow?: boolean }) {
  const [left, right, top, bottom] = [40, narrow ? 24 : 40, 24, height - 32]
  const values = series.flatMap((s) => s.points.flatMap((p) => (p.value === null ? [] : [p.value])))
  const low = Math.max(0, Math.floor((Math.min(...values) - 5) / 20) * 20)
  const high = Math.min(100, Math.ceil(Math.max(...values) / 20) * 20) || 20
  const years = series[0]!.points
  const pad = narrow ? 26 : 60
  const x = (i: number) => left + pad + ((width - left - right - 2 * pad) * i) / (years.length - 1)
  const y = (v: number) => bottom - ((bottom - top) * (v - low)) / (high - low || 1)
  const ticks = Array.from({ length: Math.round((high - low) / 20) + 1 }, (_, i) => low + i * 20)
  const labels = years.map((_, i) => {
    const own = series.flatMap((s) => (s.points[i]!.value === null ? [] : [{ code: s.code, value: s.points[i]!.value }]))
    const at = spread(own.map((o) => y(o.value) - 12), top - 8, bottom - 6)
    return own.map((o, n) => ({ ...o, y: at[n]! }))
  })
  return (
    <svg className={narrow ? 'narrow' : 'wide-only'} viewBox={`0 0 ${width} ${height}`}>
      <defs>
        {series.map((s) => (
          <linearGradient key={s.code} id={`area-${s.code}${narrow ? '-n' : ''}`} className={SERIES[s.code]} x1="0" x2="0" y1="0" y2="1">
            <stop offset="0" stopColor="currentColor" stopOpacity="0.16" />
            <stop offset="1" stopColor="currentColor" stopOpacity="0" />
          </linearGradient>
        ))}
      </defs>
      {ticks.map((t) => (
        <g key={t}>
          <line className="grid" x1={left} x2={width - right} y1={y(t)} y2={y(t)} />
          <text className="axis" x={left - 8} y={y(t) + 4} textAnchor="end">
            {t}%
          </text>
        </g>
      ))}
      {years.map((p, i) => (
        <text key={p.year} className="axis" x={x(i)} y={height - 10} textAnchor="middle">
          {p.year}년{!narrow && p.note && ` (${p.note})`}
        </text>
      ))}
      {series.map((s) => (
        <g key={s.code} className={SERIES[s.code]}>
          {runs(s.points).map((run) => {
            const line = run.map(({ i, value }) => `${x(i).toFixed(1)} ${y(value).toFixed(1)}`).join('L')
            return (
              <g key={run[0]!.i}>
                <path d={`M${line}V${bottom}H${x(run[0]!.i).toFixed(1)}Z`} fill={`url(#area-${s.code}${narrow ? '-n' : ''})`} />
                <path className="series" d={`M${line}`} />
              </g>
            )
          })}
          {s.points.map(
            (p, i) =>
              p.value !== null && (
                <circle key={p.year} className="dot" cx={x(i)} cy={y(p.value)} r="4.5">
                  <title>{`${p.year}년 ${METRICS[s.code].name} ${percent(String(p.value))}`}</title>
                </circle>
              ),
          )}
        </g>
      ))}
      {labels.map((own, i) =>
        own.map((o) => (
          <text key={`${o.code}${i}`} className="value-label" x={x(i)} y={o.y} textAnchor="middle">
            <tspan className={SERIES[o.code]}>●</tspan> {percent(String(o.value))}
          </text>
        )),
      )}
    </svg>
  )
}

/** 값이 이어지는 구간. 숨긴 해나 자료가 없는 해를 건너뛰어 잇지 않는다 */
function runs(points: Point[]): { i: number; value: number }[][] {
  const found: { i: number; value: number }[][] = []
  points.forEach(({ value }, i) => {
    if (value === null) return
    if (points[i - 1]?.value == null) found.push([])
    found.at(-1)!.push({ i, value })
  })
  return found
}

export const LEVEL_TONE = { AT_RISK: 'warn', IN_PROGRESS: 'info', ACHIEVED: 'good' } as const

/** 달성률이 주의(80%)와 달성(100%) 기준의 어디에 있는지. 120%에서 자르고 숫자로 알린다 */
export function GoalGauge({ code, row }: { code: MetricCode; row: Progress }) {
  if (row.achievement_status !== 'OK' || !row.achievement_level) return null
  const pct = Number(row.achievement_pct)
  const at = (v: number) => `${(Math.min(Math.max(v, 0), 120) / 120) * 100}%`
  return (
    <div className={`gauge ${LEVEL_TONE[row.achievement_level]}`} aria-hidden="true">
      <div className="gauge-head">
        <strong>{percent(row.achievement_pct)}</strong>
        <span>
          실적 {show(code, row).text} / 목표 {target(code, row)}
        </span>
      </div>
      <svg width="100%" height="62">
        <rect className="rail" x="0" y="8" width="100%" height="14" rx="7" />
        {pct > 0 && <rect className="fill" x="0" y="8" width={at(pct)} height="14" rx="7" />}
        {[80, 100].map((v) => (
          <line key={v} className="mark" x1={at(v)} x2={at(v)} y1="2" y2="30" />
        ))}
        <text className="axis" x="0" y="44">
          0%
        </text>
        {[
          [80, '주의'],
          [100, '달성'],
        ].map(([v, name]) => (
          <text key={v} className="axis" x={at(v as number)} y="44" textAnchor="middle">
            {v}%
            <tspan x={at(v as number)} dy="15">
              {name}
            </tspan>
          </text>
        ))}
        <text className="axis end" x="100%" y="44" textAnchor="end">
          120%+
        </text>
      </svg>
    </div>
  )
}

/** 연도별 실적의 막대와 목표의 점선. year: 지금 보는 해 */
export function YearGoalBars({ code, rows, year }: { code: MetricCode; rows: Progress[]; year: number }) {
  const own = rows.toSorted((a, b) => a.ref_year - b.ref_year).slice(-6)
  if (own.length < 2 || !own.some((r) => r.status === 'OK')) return null
  const goal = (r: Progress) => (r.target_state === 'SET' && r.target_value !== null ? Number(r.target_value) : null)
  const most = Math.max(...own.flatMap((r) => [r.status === 'OK' ? Number(r.value) : 0, goal(r) ?? 0])) || 1
  const [top, floor] = [12, 172]
  const y = (v: number) => floor - ((floor - top) * v) / most
  const step = 100 / own.length
  return (
    <div className="chart" aria-hidden="true">
      <ul className="legend">
        <li className="s1">실적</li>
        {own.some((r) => goal(r) !== null) && <li className="goal">목표</li>}
      </ul>
      <svg className="years-chart" width="100%" height="232">
        <line className="grid" x1="0" x2="100%" y1={floor} y2={floor} />
        {own.map((r, i) => {
          const set = goal(r)
          const value = r.status === 'OK' ? Number(r.value) : null
          return (
            // 해마다 가운데를 0으로 둔 작은 그림. 화면이 넓어져도 막대가 굵어지지 않는다
            <svg key={r.ref_year} x={`${step * (i + 0.5)}%`} className={r.ref_year === year ? 'now' : undefined}>
              {value !== null && value > 0 && (
                <rect className="column" x="-20" width="40" y={y(value)} height={floor - y(value)} rx="4">
                  <title>{`${r.ref_year}년 실적 ${show(code, r).text}`}</title>
                </rect>
              )}
              {set !== null && <line className="goal-line" x1="-32" x2="32" y1={y(set)} y2={y(set)} />}
              <text className="value-label" y={floor + 19} textAnchor="middle">
                {show(code, r).text}
              </text>
              <text className="axis" y={floor + 36} textAnchor="middle">
                {set === null ? '목표 없음' : `목표 ${target(code, r)}`}
              </text>
              <text className="axis year" y={floor + 54} textAnchor="middle">
                {r.ref_year}년
              </text>
            </svg>
          )
        })}
      </svg>
    </div>
  )
}

/** 목표가 있는 지표를 상태별로 나눈 비율. 이름과 개수는 바로 위의 카드에 있다 */
export function StatusMixBar({ parts }: { parts: { name: string; tone: string; count: number }[] }) {
  const all = parts.reduce((n, p) => n + p.count, 0)
  let from = 0
  return (
    <svg className="mix" width="100%" height="12" aria-hidden="true">
      {parts
        .filter((p) => p.count)
        .map((p) => {
          const x = from
          from += (p.count / all) * 100
          return (
            <rect key={p.name} className={p.tone} x={`${x}%`} width={`${(p.count / all) * 100}%`} height="12">
              <title>{`${p.name} ${p.count}개`}</title>
            </rect>
          )
        })}
    </svg>
  )
}
