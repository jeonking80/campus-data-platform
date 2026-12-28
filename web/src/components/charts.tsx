'use client'

import { useRouter } from 'next/navigation'
import { useState } from 'react'
import { Bar, BarChart, CartesianGrid, LabelList, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { cn } from '@/lib/cn'
import { amount, METRICS, type MetricCode, PERIOD } from '@/lib/metrics'

/** 누르고 가리키는 그래프. 같은 값의 표가 늘 함께 있으므로 화면 낭독기에는 표만 읽어준다. 색은 globals.css의 --s1~3 */

/** 지표의 색은 순서가 아니라 지표를 따라간다. 볼 수 있는 지표가 적은 교수에게도 같은 색이다 */
const COLORS: Partial<Record<MetricCode, string>> = { EMP_INFO_RATE: 'var(--s2)', LOCAL_SETTLE_RATE: 'var(--s3)', PROGRAM_PART_RATE: 'var(--s2)', PROGRAM_COMPLETION_RATE: 'var(--s3)' }
const colorOf = (code: MetricCode) => COLORS[code] ?? 'var(--s1)'
// 다른 선 위에 놓여도 읽히게 글자 둘레를 바탕색으로 두른다
const LABEL = { fill: 'var(--ink)', fontSize: 12, fontWeight: 650, stroke: 'var(--surface)', strokeWidth: 4, paintOrder: 'stroke' }
const AXIS = { fill: 'var(--muted)', fontSize: 12 }

/** 1, 2, 5의 배수로 끊은 눈금. 네댓 칸이 되게 한다 */
function ticks(low: number, high: number, most = Infinity): number[] {
  const rough = Math.max((high - low) / 4, 0.1)
  const unit = 10 ** Math.floor(Math.log10(rough))
  const step = [1, 2, 5, 10].map((n) => n * unit).find((n) => n >= rough)!
  const [first, last] = [Math.floor(low / step), Math.ceil(high / step)]
  return Array.from({ length: last - first + 1 }, (_, i) => Number(((first + i) * step).toFixed(6))).filter((t) => t <= most)
}

/** note: 아직 끝나지 않은 기간의 이름(잠정, 진행 중) */
export type Point = { year: number; value: number | null; note: string | null }
export type Series = { code: MetricCode; points: Point[] }

function Pop({ title, note, lines }: { title: string; note?: string | null; lines: { name: string; text: string; color?: string }[] }) {
  return (
    <div className="min-w-36 rounded-[10px] border border-line bg-surface px-3 py-2 text-[13px] shadow-pop">
      <p className="mb-1 font-semibold">
        {title}
        {note && <span className="tag">{note}</span>}
      </p>
      {lines.map((l) => (
        <p key={l.name} className="flex items-center gap-2">
          {l.color && <span className="size-2 rounded-full" style={{ background: l.color }} />}
          <span className="text-muted">{l.name}</span>
          <span className="ml-auto pl-3 font-semibold tabular-nums">{l.text}</span>
        </p>
      ))}
    </div>
  )
}

/** 연도별 추이. 범례를 누르면 선을 끄고 켠다. 끝나지 않은 기간으로 가는 선은 점선이다. to: 연도를 누르면 갈 곳 */
export function TrendChart({ series, main, to, height = 290 }: { series: Series[]; main: MetricCode; to?: string; height?: number }) {
  const router = useRouter()
  const [off, setOff] = useState<string[]>([])
  const years = (series[0]?.points ?? []).filter((_, i) => series.some((s) => s.points[i]?.value != null)).map((p) => p.year)
  if (!years.length) return <p className="empty thin">그릴 값이 없습니다.</p>
  const at = (s: Series, year: number) => s.points.find((p) => p.year === year)
  const data = years.map((year, i) => ({
    year,
    note: series.map((s) => at(s, year)?.note).find(Boolean) ?? null,
    ...Object.fromEntries(
      series.flatMap((s) => {
        const [now, next] = [at(s, year), at(s, years[i + 1] ?? 0)]
        // 잠정은 점선으로 잇는다. 진행 중은 한 해를 다 채운 값이 아니어서 잇지 않고 점만 찍는다
        return [
          [s.code, now?.note ? null : now?.value],
          [`${s.code}~`, now?.note || next?.note === PERIOD.PROVISIONAL ? now?.value : null],
        ]
      }),
    ),
  }))
  const shown = series.filter((s) => s.code === main || !off.includes(s.code))
  const { unit } = METRICS[main]
  const values = shown.flatMap((s) => s.points.flatMap((p) => p.value ?? []))
  const scale = unit === '%' ? ticks(Math.max(0, Math.min(...values) - 5), Math.max(...values) + 3, 100) : ticks(0, Math.max(...values) * 1.08)
  const open = data.find((d) => d.note)?.note
  // 고른 지표의 값. 바로 위로 다른 선이 지나가면 점 아래에 적는다
  const label = (noted: boolean) =>
    function Value({ x, y, width, index }: { x?: unknown; y?: unknown; width?: unknown; index?: number }) {
      const year = years[index ?? -1]
      const value = shown.find((s) => s.code === main)?.points.find((p) => p.year === year)?.value
      if (year === undefined || value == null || !!data[index!]?.note !== noted) return null
      const span = scale.at(-1)! - scale[0]!
      const under = shown.some((s) => s.code !== main && (at(s, year)?.value ?? -Infinity) > value && at(s, year)!.value! < value + span * 0.12)
      return (
        <text x={Number(x) + Number(width ?? 0) / 2} y={Number(y) + (under ? 22 : -10)} textAnchor="middle" {...LABEL}>
          {amount(main, String(value))}
        </text>
      )
    }
  return (
    <div aria-hidden="true">
      <div className="mb-2 flex flex-wrap items-center gap-1 text-xs">
        {series.map(({ code }) => {
          const on = shown.some((s) => s.code === code)
          return (
            <span
              key={code}
              className={cn('inline-flex items-center gap-1.5 rounded-md px-2 py-1 font-medium text-muted select-none', code === main ? 'bg-mute-soft font-semibold text-ink' : 'cursor-pointer hover:bg-sunken', !on && 'opacity-50')}
              onClick={() => code !== main && setOff(on ? [...off, code] : off.filter((c) => c !== code))}
            >
              <span className="h-[3px] w-3 rounded-full" style={{ background: on ? colorOf(code) : 'var(--mute-mark)' }} />
              {METRICS[code].name}
            </span>
          )
        })}
        {open && (
          <span className="ml-auto inline-flex items-center gap-1.5 text-muted">
            <span className="size-2.5 rounded-full border-2 border-edge" />
            {open === PERIOD.PROVISIONAL ? '잠정' : '진행 중 (아직 한 해가 끝나지 않음)'}
          </span>
        )}
      </div>
      <ResponsiveContainer width="100%" height={height}>
        <LineChart
          data={data}
          margin={{ top: 22, right: 24, bottom: 0, left: 0 }}
          accessibilityLayer={false}
          className={to && 'cursor-pointer'}
          onClick={(e) => to && e?.activeLabel && router.push(`${to}?year=${e.activeLabel}`, { scroll: false })}
        >
          <CartesianGrid vertical={false} stroke="var(--line)" />
          <XAxis dataKey="year" tickFormatter={(y) => `${y}년`} tick={AXIS} tickLine={false} axisLine={{ stroke: 'var(--line)' }} padding={{ left: 28, right: 28 }} />
          <YAxis domain={[scale[0]!, scale.at(-1)!]} ticks={scale} interval={0} tickFormatter={(v) => `${v}${unit}`} tick={AXIS} tickLine={false} axisLine={false} width={46} />
          <Tooltip
            cursor={{ stroke: 'var(--edge)', strokeDasharray: '3 3' }}
            isAnimationActive={false}
            content={({ active, label }) => {
              const year = Number(label)
              return (
                active && (
                  <Pop
                    title={`${year}년`}
                    note={data.find((d) => d.year === year)?.note}
                    lines={shown.map((s) => ({ name: METRICS[s.code].name, color: colorOf(s.code), text: at(s, year)?.value == null ? '값 없음' : amount(s.code, String(at(s, year)?.value)) }))}
                  />
                )
              )
            }}
          />
          {shown
            .toSorted((a, b) => Number(a.code === main) - Number(b.code === main))
            .flatMap(({ code }) => {
              const on = code === main
              const look = { type: 'linear' as const, stroke: colorOf(code), strokeWidth: on ? 2.5 : 1.75, strokeOpacity: on ? 1 : 0.55, isAnimationActive: false, activeDot: { r: 5, strokeWidth: 2, stroke: 'var(--surface)' } }
              return [
                <Line
                  key={`${code}~`}
                  dataKey={`${code}~`}
                  {...look}
                  strokeDasharray="5 4"
                  dot={({ cx, cy, index }) =>
                    data[index]?.note && cy != null ? <circle key={index} cx={cx} cy={cy} r={on ? 4.5 : 3.5} fill="var(--surface)" stroke={colorOf(code)} strokeWidth={2} strokeDasharray="0" /> : <g key={index} />
                  }
                >
                  {on && <LabelList content={label(true)} />}
                </Line>,
                <Line key={code} dataKey={code} {...look} dot={{ r: on ? 4 : 3, fill: colorOf(code), fillOpacity: 1, strokeWidth: 0 }}>
                  {on && <LabelList content={label(false)} />}
                </Line>,
              ]
            })}
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}

export type YearBar = { year: number; value: number | null; target: number | null; note: string | null }

/** 연도별 실적 막대와 그해의 목표 선. 고른 연도만 진하다. 높이는 놓인 칸에 맞춘다. to: 연도를 누르면 갈 곳 */
export function YearBars({ code, bars, year, to }: { code: MetricCode; bars: YearBar[]; year: number; to: string }) {
  const router = useRouter()
  const { unit } = METRICS[code]
  const scale = ticks(0, Math.max(...bars.flatMap((b) => [b.value ?? 0, b.target ?? 0])) * 1.05)
  const say = (v: number | null | undefined) => (v == null ? '값 없음' : amount(code, String(v)))
  if (!bars.some((b) => b.value !== null)) return <p className="empty thin">그릴 값이 없습니다.</p>
  return (
    <div className="flex flex-1 flex-col" aria-hidden="true">
      <div className="mb-2 flex flex-wrap gap-4 text-xs text-muted">
        <span className="inline-flex items-center gap-1.5">
          <span className="size-2.5 rounded-[3px] bg-brand" />
          실적
        </span>
        {bars.some((b) => b.target !== null) && (
          <span className="inline-flex items-center gap-1.5">
            <span className="w-4 border-t-2 border-ink" />
            목표
          </span>
        )}
      </div>
      <div className="relative min-h-[260px] flex-1">
        <div className="absolute inset-0">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={bars} margin={{ top: 22, right: 8, bottom: 0, left: 0 }} accessibilityLayer={false} className="cursor-pointer" onClick={(e) => e?.activeLabel && router.push(`${to}?year=${e.activeLabel}`, { scroll: false })}>
              <CartesianGrid vertical={false} stroke="var(--line)" />
              <XAxis dataKey="year" tickFormatter={(y) => `${y}년`} tick={AXIS} tickLine={false} axisLine={{ stroke: 'var(--line)' }} />
              <YAxis domain={[0, scale.at(-1)!]} ticks={scale} interval={0} tickFormatter={(v) => `${v}${unit}`} tick={AXIS} tickLine={false} axisLine={false} width={52} />
              <Tooltip
                cursor={{ fill: 'var(--mute-soft)', opacity: 0.6 }}
                isAnimationActive={false}
                content={({ active, label }) => {
                  const bar = bars.find((b) => b.year === Number(label))
                  if (!active || !bar) return null
                  const rate = bar.value !== null && bar.target ? [{ name: '달성률', text: `${((bar.value / bar.target) * 100).toFixed(1)}%` }] : []
                  return <Pop title={`${bar.year}년`} note={bar.note} lines={[{ name: '실적', text: say(bar.value) }, ...(bar.target === null ? [] : [{ name: '목표', text: say(bar.target) }]), ...rate]} />
                }}
              />
              <Bar
                dataKey="value"
                maxBarSize={56}
                isAnimationActive={false}
                shape={(p) => {
                  const { x, y, width, height: h } = p
                  const payload = p.payload as YearBar | undefined
                  return (
                    <g>
                      <path d={`M${x},${y + h}v${-Math.max(0, h - 4)}q0,-4 4,-4h${width - 8}q4,0 4,4v${Math.max(0, h - 4)}z`} fill={payload?.year === year ? 'var(--brand)' : 'var(--below)'} />
                      <text x={x + width / 2} y={h > 28 ? y + 18 : y - 8} textAnchor="middle" fontSize={12} fontWeight={650} fill={h > 28 && payload?.year === year ? 'var(--surface)' : 'var(--ink)'}>
                        {say(payload?.value)}
                      </text>
                    </g>
                  )
                }}
              />
              {/* 실적이 없는 해에도 목표는 보인다 */}
              <Line
                dataKey="target"
                stroke="none"
                activeDot={false}
                isAnimationActive={false}
                dot={({ cx, cy, index, points }) => {
                  const half = points[1] ? Math.min(36, Math.abs(points[1].x! - points[0]!.x!) * 0.42) : 36
                  return cy == null ? <g key={index} /> : <line key={index} className="goal" x1={cx! - half} x2={cx! + half} y1={cy} y2={cy} stroke="var(--ink)" strokeWidth={2} />
                }}
              />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  )
}

/** 지난 흐름을 보여주는 작은 선. 마지막 점이 고른 연도다. open: 끝나지 않은 기간의 이름. 큰 그래프처럼 속이 빈 점으로 찍고, 잠정은 점선으로 잇고 진행 중은 잇지 않는다 */
export function Spark({ values, open }: { values: (number | null)[]; open: string | null }) {
  const known = values.flatMap((v, i) => (v === null ? [] : [{ v, i }]))
  if (known.length < 2) return <div className="h-7" />
  const [low, high] = [Math.min(...known.map((k) => k.v)), Math.max(...known.map((k) => k.v))]
  const points = known.map(({ v, i }) => [4 + (i / (values.length - 1)) * 92, high === low ? 14 : 23 - ((v - low) / (high - low)) * 18] as const)
  const [x, y] = points.at(-1)!
  const line = { fill: 'none', stroke: 'currentColor', strokeWidth: 1.5, strokeOpacity: 0.55, vectorEffect: 'non-scaling-stroke' } as const
  const dot = { x1: x, x2: x, y1: y, y2: y, strokeLinecap: 'round', vectorEffect: 'non-scaling-stroke' } as const
  return (
    <svg className="block h-7 w-full overflow-visible text-brand" viewBox="0 0 100 28" preserveAspectRatio="none" aria-hidden="true">
      <polyline points={(open ? points.slice(0, -1) : points).join(' ')} {...line} />
      {open === PERIOD.PROVISIONAL && <polyline points={points.slice(-2).join(' ')} {...line} strokeDasharray="3 3" />}
      <line {...dot} stroke="currentColor" strokeWidth="7" />
      {open && <line {...dot} stroke="var(--surface)" strokeWidth="3.5" />}
    </svg>
  )
}
