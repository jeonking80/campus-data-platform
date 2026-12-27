import Link from 'next/link'
import { change, METRICS, type MetricCode, parts, type Row, show } from '@/lib/metrics'

/** 지표 하나의 값, 전년 비교, 분자와 분모. href: 근거를 따라가는 화면 */
export function Tile({ code, row, href }: { code: MetricCode; row: Row | undefined; href?: string }) {
  const shown = show(code, row)
  const yoy = change(code, row)
  const counts = parts(code, row)
  const id = `metric-${code}`
  return (
    <article className="tile" aria-labelledby={id}>
      <h3 id={id}>
        {href ? <Link href={href}>{METRICS[code].name}</Link> : METRICS[code].name}
        <Max code={code} />
      </h3>
      <p className={shown.kind === 'OK' ? 'value' : 'value absent'}>{shown.text}</p>
      {shown.kind === 'OK' && METRICS[code].unit === '%' && (
        <div className="tile-bar" aria-hidden="true">
          <span className="fill" style={{ width: `${Math.min(100, (Number(row?.value) / most(code)) * 100)}%` }} />
        </div>
      )}
      {yoy && <p className={`sub ${trend(row?.yoy_status === 'OK' ? row.yoy_diff : null)}`}>{yoy}</p>}
      {counts && <p className="sub">{counts}</p>}
    </article>
  )
}

/** 늘었으면 up, 줄었으면 down. 색과 화살표를 붙이는 CSS 클래스 */
export const trend = (diff: string | null | undefined) => (Number(diff) > 0 ? 'up' : Number(diff) < 0 ? 'down' : '')

/** 막대의 끝. 가중 지표는 모두 채워도 100%가 아니다 */
const most = (code: MetricCode) => Number(/\d+/.exec((METRICS[code] as { max?: string }).max ?? '100')?.[0])

/** 100%가 끝이 아닌 지표에만 붙는 설명 */
export function Max({ code }: { code: MetricCode }) {
  const metric = METRICS[code]
  return 'max' in metric && <span className="tag">{metric.max}</span>
}

type Department = { key: string; name: string }

/** 학과나 집단별 비율. 막대와 값, 인원을 한 줄에 둔 표. 큰 값부터, 값이 없는 것은 뒤에 */
export function Rates({ code, departments, rowOf, head = '학과' }: { head?: string; code: MetricCode; departments: Department[]; rowOf: (department?: string) => Row | undefined }) {
  if (!departments.length) return <p className="empty">데이터 없음</p>
  const whole = rowOf()
  const line = whole?.status === 'OK' ? Number(whole.value) : null
  const amount = (key: string) => (rowOf(key)?.status === 'OK' ? Number(rowOf(key)?.value) : -1)
  const sorted = departments.toSorted((a, b) => amount(b.key) - amount(a.key))
  const [top, bottom] = METRICS[code].unit === '%' && 'parts' in METRICS[code] ? METRICS[code].parts : ['', '']
  return (
    <>
      {line !== null && (
        <ul className="legend">
          <li className="s1">대학 전체 이상</li>
          <li className="below">대학 전체 미만</li>
        </ul>
      )}
      <div className="scroll" tabIndex={0} role="region" aria-label={`${head}별 ${METRICS[code].name} 표`}>
        <table className="rates">
          <thead>
            <tr>
              <th scope="col">{head}</th>
              <th scope="col">
                {METRICS[code].name}
                {line !== null && <span className="key">대학 전체 {show(code, whole).text}</span>}
              </th>
              <th scope="col">{top}</th>
              <th scope="col">{bottom}</th>
            </tr>
          </thead>
          <tbody>
            {sorted.map(({ key, name }) => {
              const row = rowOf(key)
              const shown = show(code, row)
              const count = (value: string | null | undefined) => (row?.status === 'OK' ? Number(value).toLocaleString('ko-KR') : '–')
              return (
                <tr key={key}>
                  <th scope="row">{name}</th>
                  <td>
                    <span className="track" aria-hidden="true">
                      {shown.kind === 'OK' && <span className={line !== null && Number(row?.value) < line ? 'bar below' : 'bar'} style={{ width: `${Number(row?.value)}%` }} />}
                      {line !== null && <span className="line" style={{ left: `${line}%` }} />}
                    </span>
                    <span className={shown.kind === 'OK' ? 'amount' : 'amount absent'}>{shown.text}</span>
                  </td>
                  <td className="number">{count(row?.numerator)}</td>
                  <td className="number">{count(row?.denominator)}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </>
  )
}

/** 여러 지표를 한 표에. 줄은 학과나 연도 */
export function MetricTable({ head, codes, lines }: { head: string; codes: MetricCode[]; lines: { key: string; name: string; note?: string | null; rowOf: (code: MetricCode) => Row | undefined }[] }) {
  if (!lines.length) return <p className="empty">데이터 없음</p>
  return (
    <div className="scroll" tabIndex={0} role="region" aria-label={`${head}별 ${codes.map((c) => METRICS[c].name).join(', ')} 표`}>
      <table>
        <thead>
          <tr>
            <th scope="col">{head}</th>
            {codes.map((c) => (
              <th key={c} scope="col" className="number">
                {METRICS[c].name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {lines.map(({ key, name, note, rowOf }) => (
            <tr key={key}>
              <th scope="row">
                {name}
                {note && <span className="tag">{note}</span>}
              </th>
              {codes.map((c) => {
                const shown = show(c, rowOf(c))
                return (
                  <td key={c} className={shown.kind === 'OK' ? 'number' : 'number absent'}>
                    {shown.text}
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
