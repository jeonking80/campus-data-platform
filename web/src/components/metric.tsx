import Link from 'next/link'
import { Table } from '@/components/table'
import { METRICS, type MetricCode, type Row, show } from '@/lib/metrics'

/** 100%가 끝이 아닌 지표에만 붙는 설명 */
export function Max({ code }: { code: MetricCode }) {
  const metric = METRICS[code]
  return 'max' in metric && <span className="tag">{metric.max}</span>
}

type Group = { key: string; name: string; href?: string }

/** 학과나 집단별 비율. 막대와 값, 인원을 한 줄에 둔 표. 큰 값부터, 값이 없는 것은 뒤에. 세로 점선은 대학 전체 */
export function Rates({ code, groups, rowOf, head = '학과' }: { head?: string; code: MetricCode; groups: Group[]; rowOf: (key?: string) => Row | undefined }) {
  if (!groups.length) return <p className="empty thin">데이터 없음</p>
  const metric = METRICS[code]
  const whole = rowOf()
  const line = whole?.status === 'OK' ? Number(whole.value) : null
  const value = (key: string) => (rowOf(key)?.status === 'OK' ? Number(rowOf(key)?.value) : null)
  const sorted = groups.toSorted((a, b) => (value(b.key) ?? -1) - (value(a.key) ?? -1))
  const [top, bottom] = 'parts' in metric ? metric.parts : ['', '']
  return (
    <div className="scroll rates" tabIndex={0} role="region" aria-label={`${head}별 ${metric.name} 표`}>
      <table>
        <thead>
          <tr>
            <th scope="col">{head}</th>
            <th scope="col">
              {metric.name}
              {line !== null && <span className="ml-3 border-l border-dashed border-muted pl-2">대학 전체 {show(code, whole).text}</span>}
            </th>
            <th scope="col">{top}</th>
            <th scope="col">{bottom}</th>
          </tr>
        </thead>
        <tbody>
          {sorted.map(({ key, name, href }) => {
            const row = rowOf(key)
            const shown = show(code, row)
            const own = value(key)
            const count = (n: string | null | undefined) => (row?.status === 'OK' ? Number(n).toLocaleString('ko-KR') : '–')
            const gap = own !== null && line !== null ? own - line : null
            return (
              <tr key={key} data-hint={gap === null ? undefined : Math.abs(gap) < 0.05 ? '대학 전체와 같음' : `대학 전체보다 ${Math.abs(gap).toFixed(1)}%p ${gap > 0 ? '높음' : '낮음'}`}>
                <th scope="row">
                  {href ? (
                    <Link href={href} prefetch={false}>
                      {name}
                    </Link>
                  ) : (
                    name
                  )}
                </th>
                <td>
                  <span className="track" aria-hidden="true">
                    {own !== null && <span className={line !== null && own < line ? 'bar below' : 'bar'} style={{ width: `${own}%` }} />}
                    {line !== null && <span className="line" style={{ left: `${line}%` }} />}
                  </span>
                  <span className={shown.kind === 'OK' ? 'amount' : 'amount absent'} data-term={shown.kind === 'OK' ? undefined : shown.text}>
                    {shown.text}
                  </span>
                </td>
                <td className="number">{count(row?.numerator)}</td>
                <td className="number">{count(row?.denominator)}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

/** 여러 지표를 한 표에. 줄은 학과나 연도 */
export function MetricTable({ head, codes, lines }: { head: string; codes: MetricCode[]; lines: { key: string; name: string; note?: string | null; rowOf: (code: MetricCode) => Row | undefined }[] }) {
  if (!lines.length) return <p className="empty thin">데이터 없음</p>
  const names = codes.map((c) => METRICS[c].name)
  return (
    <Table name={`${head}별 ${names.join(', ')}`} head={[head, ...names]} numbers={names}>
      {lines.map(({ key, name, note, rowOf }) => (
        <tr key={key}>
          <th scope="row">
            {name}
            {note && (
              <span className="tag" data-term={note}>
                {note}
              </span>
            )}
          </th>
          {codes.map((c) => {
            const shown = show(c, rowOf(c))
            return (
              <td key={c} className={shown.kind === 'OK' ? 'number' : 'number absent'}>
                <span data-term={shown.kind === 'OK' ? undefined : shown.text}>{shown.text}</span>
              </td>
            )
          })}
        </tr>
      ))}
    </Table>
  )
}
