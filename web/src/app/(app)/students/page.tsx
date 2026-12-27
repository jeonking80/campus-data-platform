import { Download } from 'lucide-react'
import type { Metadata } from 'next'
import Link from 'next/link'
import { redirect } from 'next/navigation'
import { Badge } from '@/components/badge'
import { PageHead } from '@/components/page-head'
import { Pager } from '@/components/pager'
import { Table } from '@/components/table'
import { asCurrentUser } from '@/lib/current'
import { release } from '@/lib/dashboard'
import { MINE, screens, STUDENTS } from '@/lib/roles'
import { address, searched, STUDENT_SEARCH } from '@/lib/search'
import { sortLink, sortOf } from '@/lib/sort'
import { cells, COLUMNS, count, departments, list, PAGE, SORTS, STATUS, STATUS_TONE } from '@/lib/students'
import { search } from './actions'

export const metadata: Metadata = { title: STUDENTS.name }

export default async function Students({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const asked = await searchParams
  const q = await searched(STUDENT_SEARCH)
  const found = await asCurrentUser(async (db, user) => {
    const all = { q: '', department: '', status: '' }
    const own = screens(user.role)
    if (own.includes(MINE)) return { mine: (await list(db, all))[0]?.student_key ?? null }
    if (!own.includes(STUDENTS)) return null
    const choices = await departments(db)
    const filter = { q, department: choices.find((d) => d.key === asked.department)?.key ?? '', status: Object.keys(STATUS).find((s) => s === asked.status) ?? '' }
    const total = await count(db, filter)
    const pages = Math.max(1, Math.ceil(total / PAGE))
    const page = Math.min(pages, Math.max(1, Math.trunc(Number(asked.page)) || 1))
    const sort = sortOf(SORTS, asked.sort)
    return { sort, status: await release(db), choices, filter, total, pages, page, rows: await list(db, filter, page, PAGE, sort) }
  })
  if (found?.mine) redirect(`/students/${found.mine}`)
  if (!found || !found.rows)
    return (
      <>
        <h1>{found ? MINE.name : STUDENTS.name}</h1>
        <p className="empty">{found ? '학사 시스템에서 받은 정보가 없습니다.' : '이 화면은 교수, 취업지원 담당자, 사업단 담당자만 볼 수 있습니다.'}</p>
      </>
    )

  const { filter, total, page, pages, sort } = found
  const to = (change: object) => address(STUDENTS.href, { department: filter.department, status: filter.status, sort, ...change })
  const link = (key: string) => sortLink(sort, (next) => to({ sort: next }), key)
  return (
    <>
      <PageHead title={STUDENTS.name} tip="역할에 따라 볼 수 있는 학생만 보입니다. 상세 열람과 내려받기는 누구의 정보를 보았는지 기록됩니다." release={found.status} />
      {asked.limited === '1' && (
        <p className="alert" role="alert">
          내려받지 못했습니다. 체험 계정은 여러 사람이 함께 쓰므로 한 시간에 내려받을 수 있는 양을 정해 두었습니다. 잠시 뒤에 다시 시도하세요.
        </p>
      )}
      {found.choices.length === 0 ? (
        <p className="empty">아직 학생 정보를 올리지 않았습니다.</p>
      ) : (
        <>
          <section className="section-card" aria-labelledby="found">
            <div className="card-head items-end">
              <h2 id="found">
                학생 {total.toLocaleString('ko-KR')}명 {pages > 1 && <span className="scope">{`${pages}쪽 가운데 ${page}쪽`}</span>}
              </h2>
              <div className="flex flex-wrap items-end gap-2.5">
                <form className="search" action={search} role="search">
                  <label>
                    이름 또는 학번
                    <input key={q} name="q" type="search" defaultValue={q} maxLength={50} autoComplete="off" />
                  </label>
                  <label>
                    학과
                    <select key={filter.department} name="department" defaultValue={filter.department}>
                      <option value="">모든 학과</option>
                      {found.choices.map((d) => (
                        <option key={d.key} value={d.key}>
                          {d.name}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    학적 상태
                    <select key={filter.status} name="status" defaultValue={filter.status}>
                      <option value="">모든 상태</option>
                      {Object.entries(STATUS).map(([code, name]) => (
                        <option key={code} value={code}>
                          {name}
                        </option>
                      ))}
                    </select>
                  </label>
                  <button className="button primary" type="submit">
                    찾기
                  </button>
                </form>
                {total > 0 && (
                  <form action="/students/download" method="post">
                    <input type="hidden" name="q" value={filter.q} />
                    <input type="hidden" name="department" value={filter.department} />
                    <input type="hidden" name="status" value={filter.status} />
                    <button className="button" type="submit">
                      <Download size={15} aria-hidden="true" />
                      엑셀로 내려받기
                    </button>
                  </form>
                )}
              </div>
            </div>
            {total === 0 ? (
              <p className="empty">조건에 맞는 학생이 없습니다.</p>
            ) : (
              <Table name="학생 목록" head={COLUMNS} sortable={false} links={{ 학번: link('no'), 이름: link('name'), 학과: link('department'), 학년: link('grade'), 입학연도: link('admission'), 졸업일: link('graduated') }}>
                {found.rows.map((s) => {
                  const [no, name, ...rest] = cells(s)
                  return (
                    <tr key={s.student_key}>
                      <td>{no}</td>
                      <th scope="row">
                        {/* 미리 읽으면 열지 않은 학생이 열람으로 기록될 수 있다 */}
                        <Link href={`/students/${s.student_key}`} prefetch={false}>
                          {name}
                        </Link>
                      </th>
                      {rest.map((value, i) => (
                        <td key={COLUMNS[i + 2]}>{COLUMNS[i + 2] === '학적 상태' ? <Badge tone={STATUS_TONE[s.status_code] ?? 'mute'}>{value}</Badge> : value}</td>
                      ))}
                    </tr>
                  )
                })}
              </Table>
            )}
          </section>
          <Pager before={page > 1 && to({ page: page - 1 })} after={page < pages && to({ page: page + 1 })} at={`${page} / ${pages}`} />
        </>
      )}
    </>
  )
}
