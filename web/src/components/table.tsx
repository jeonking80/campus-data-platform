'use client'

import { ArrowDown, ArrowUp, ArrowUpDown } from 'lucide-react'
import Link from 'next/link'
import { Children, type ReactNode, useRef, useState } from 'react'

/** 오른쪽으로 맞추는 열 */
export const NUMBERS = new Set(['입력', '적재', '격리', '다시 읽은 중복', '이전 격리', '걸린 시간', '건수', '학점', '점수', '진도', '목표', '실적', '달성률', '현장실습 건수', '수료 건수'])

/** 서버가 차례를 정하는 열. sorted: 지금 이 열로 세웠는지 */
export type SortLink = { href: string; sorted?: 'ascending' | 'descending' }
type Sort = { column: number; down: boolean; order: number[] }

/** 표. 열의 이름을 누르면 화면에 보이는 값으로 줄을 바꿔 세운다. sortable=false: 한 쪽만 받은 목록처럼 여기서 바꾸면 안 되는 표
 *  terms: 가리키면 뜻이 뜨는 열. numbers: 숫자로 오른쪽에 맞추는 열을 더한다. links: 누르면 서버에서 다시 세워 받는 열 */
export function Table({
  name,
  head,
  children,
  sortable = true,
  terms = [],
  numbers = [],
  links,
}: {
  name: string
  head: string[]
  children: ReactNode
  sortable?: boolean
  terms?: readonly string[]
  numbers?: readonly string[]
  links?: Record<string, SortLink>
}) {
  const body = useRef<HTMLTableSectionElement>(null)
  const [sort, setSort] = useState<Sort | null>(null)
  const rows = Children.toArray(children)
  const live = sort && sort.order.length === rows.length ? sort : null
  const press = (column: number) => {
    const now = live?.order ?? rows.map((_, i) => i)
    const values = new Map([...(body.current?.rows ?? [])].map((tr, at) => [now[at]!, valueOf(tr.cells[column])]))
    const numeric = [...values.values()].every((v) => v === null || typeof v === 'number')
    const first = numeric // 숫자는 큰 것부터, 글자는 가나다부터
    if (live?.column === column && live.down !== first) return setSort(null)
    const down = live?.column === column ? !live.down : first
    const order = rows.map((_, i) => i).sort((a, b) => compare(values.get(a) ?? null, values.get(b) ?? null, down))
    setSort({ column, down, order })
  }
  return (
    <div className="scroll" tabIndex={0} role="region" aria-label={`${name} 표`}>
      <table>
        <thead>
          <tr>
            {head.map((h, i) => {
              const link = links?.[h]
              const on = link ? link.sorted : live?.column === i ? (live.down ? 'descending' : 'ascending') : undefined
              const Arrow = on ? (on === 'descending' ? ArrowDown : ArrowUp) : ArrowUpDown
              return (
                <th key={h} scope="col" className={NUMBERS.has(h) || numbers.includes(h) ? 'number' : undefined} data-term={terms.includes(h) ? h : undefined} aria-sort={on}>
                  {link ? (
                    <Link href={link.href} scroll={false} prefetch={false}>
                      {h}
                      <Arrow size={12} aria-hidden="true" />
                    </Link>
                  ) : sortable && rows.length > 1 ? (
                    <button type="button" onClick={() => press(i)}>
                      {h}
                      <Arrow size={12} aria-hidden="true" />
                    </button>
                  ) : (
                    h
                  )}
                </th>
              )
            })}
          </tr>
        </thead>
        <tbody ref={body}>{live ? live.order.map((i) => rows[i]) : rows}</tbody>
      </table>
    </div>
  )
}

/** 칸의 값. 비공개, 계산 불가, 빈칸은 null이라 늘 맨 뒤로 간다 */
function valueOf(cell: HTMLTableCellElement | undefined): number | string | null {
  const text = (cell?.dataset.sort ?? cell?.textContent ?? '').trim()
  if (!text || ['–', '비공개', '계산 불가', '데이터 없음', '기록 없음'].includes(text)) return null
  const number = /^[−-]?[\d,]+(\.\d+)?\s*(%p?|개|명|건|학점)?$/.test(text) ? Number(text.replace('−', '-').replace(/[^\d.-]/g, '')) : Number.NaN
  return Number.isNaN(number) ? text : number
}

function compare(a: number | string | null, b: number | string | null, down: boolean): number {
  if (a === null || b === null) return a === b ? 0 : a === null ? 1 : -1
  const order = typeof a === 'number' && typeof b === 'number' ? a - b : String(a).localeCompare(String(b), 'ko', { numeric: true })
  return down ? -order : order
}
