import type { Metadata } from 'next'
import Form from 'next/form'
import Link from 'next/link'
import { Badge } from '@/components/badge'
import { IndustryNav } from '@/components/industry-nav'
import { PageHead } from '@/components/page-head'
import { Pager } from '@/components/pager'
import { Table } from '@/components/table'
import { TipRow } from '@/components/tip'
import { cn } from '@/lib/cn'
import { AGREEMENTS, count, list, PAGE, regions, SOON, sorts, summary } from '@/lib/companies'
import { asCurrentUser } from '@/lib/current'
import { release } from '@/lib/dashboard'
import { COMPANIES, INDUSTRY, screens } from '@/lib/roles'
import { address, cleanSearch } from '@/lib/search'
import { sortLink, sortOf } from '@/lib/sort'
import { SIDO } from '@/lib/students'

export const metadata: Metadata = { title: COMPANIES.name }

const number = (n: number) => n.toLocaleString('ko-KR')
const TERMS = [
  ['협약 유효', '협약 기간 안이거나 기한이 없는 협약'],
  ['기한 없음', '종료일을 정하지 않은 협약. 협약 유효에 넣어 셈'],
  ['만료 임박', `${SOON}일 안에 끝나는 협약`],
  ['협약 만료', '데이터 기준일 전에 끝난 협약'],
  ['협약 시작 전', '시작일이 데이터 기준일보다 뒤인 협약'],
  ['현장실습 건수, 수료 건수', '모든 학년도를 더한 값'],
] as const

export default async function Companies({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const asked = await searchParams
  const found = await asCurrentUser(async (db, user) => {
    if (!screens(user.role).includes(INDUSTRY)) return null
    const status = await release(db)
    if (!status) return null
    if (!status.asOf) return { status }
    const day = status.asOf
    const places = await regions(db)
    const interns = user.role === 'PROJECT_STAFF' // 대학 관리자는 학생의 실습 기록을 볼 수 없다
    const filter = {
      q: cleanSearch(asked.q),
      sido: places.find((s) => s === asked.sido) ?? '',
      state: Object.keys(AGREEMENTS).find((s) => s === asked.state) ?? '',
      sort: sortOf(sorts(interns), asked.sort),
    }
    const total = await count(db, day, filter)
    const pages = Math.max(1, Math.ceil(total / PAGE))
    const page = Math.min(pages, Math.max(1, Math.trunc(Number(asked.page)) || 1))
    return { status, shown: { places, filter, total, pages, page, interns, states: await summary(db, day), rows: await list(db, day, filter, page, interns) } }
  })
  if (!found)
    return (
      <>
        <h1>{COMPANIES.name}</h1>
        <p className="empty">이 화면은 사업단 담당자와 대학 관리자만 볼 수 있습니다.</p>
      </>
    )

  const { status, shown } = found
  const head = <PageHead title={COMPANIES.name} tabs={<IndustryNav />} release={status} terms={shown?.interns ? TERMS : TERMS.slice(0, -1)} />
  const n = (...states: string[]) => states.reduce((sum, s) => sum + (shown?.states[s] ?? 0), 0)
  if (!shown || n(...Object.keys(AGREEMENTS)) === 0)
    return (
      <>
        {head}
        <p className="empty">아직 받은 협약 기업이 없습니다. 산학협력 실적 파일을 승인해 게시하면 여기에 나타납니다.</p>
      </>
    )

  const { filter, total, page, pages, interns } = shown
  const to = (change: object) => address(COMPANIES.href, { ...filter, ...change })
  const cards = [
    ['', '전체 협약 기업', n(...Object.keys(AGREEMENTS)), 'mute', n('BEFORE') ? `시작 전 ${number(n('BEFORE'))}개` : ''],
    ['VALID', '협약 유효', n('VALID', 'OPEN'), 'good', `기한 없음 ${number(n('OPEN'))}개`],
    ['SOON', '만료 임박', n('SOON'), 'warn', `${SOON}일 안`],
    ['EXPIRED', '협약 만료', n('EXPIRED'), 'mute', '갱신하지 않음'],
  ] as const
  const link = (key: string, first?: string) => sortLink(filter.sort, (sort) => to({ sort }), key, first)
  return (
    <>
      {head}
      <ul className="stats grid grid-cols-2 gap-2.5 lg:grid-cols-4" aria-label="협약 상태별 기업 수">
        {cards.map(([state, name, value, tone, note]) => (
          <li key={name}>
            <Link
              href={to({ state })}
              scroll={false}
              prefetch={false}
              aria-current={filter.state === state ? 'true' : undefined}
              className={cn(
                'flex h-full items-center justify-between gap-2 rounded-xl border border-line bg-surface px-4 py-2.5 text-ink transition-shadow hover:shadow-pop aria-[current]:border-brand aria-[current]:shadow-[inset_0_0_0_1px_var(--brand)]',
                tone,
              )}
            >
              <span className="min-w-0">
                <span className="flex items-center gap-2 text-[13px] text-muted">
                  {state && <span className="size-2 rounded-full bg-tone-mark" aria-hidden="true" />}
                  {name}
                </span>
                {note && <span className="block text-xs text-muted">{note}</span>}
              </span>
              <strong className={cn('text-xl font-bold tabular-nums', state === 'SOON' && value > 0 && 'text-tone')}>{number(value)}개</strong>
            </Link>
          </li>
        ))}
      </ul>
      <section className="section-card" aria-labelledby="found">
        <div className="card-head items-end">
          <TipRow
            id="found"
            tip={`성과 요약의 '참여 기업' 지표는 협약 기간에 활동이나 현장실습이 있었던 기업만 세므로 이 목록의 수와 다릅니다.${interns ? '' : ' 기업별 현장실습 건수는 학생의 기록을 볼 수 있는 사업단 담당자에게만 보입니다.'}`}
          >
            <h2 id="found">
              기업 {number(total)}개 {pages > 1 && <span className="scope">{`${pages}쪽 가운데 ${page}쪽`}</span>}
            </h2>
          </TipRow>
          <Form className="search" action={COMPANIES.href} role="search" scroll={false}>
            <label>
              기업명 또는 기업번호
              <input key={filter.q} name="q" type="search" defaultValue={filter.q} maxLength={50} autoComplete="off" />
            </label>
            <label>
              소재지
              <select key={filter.sido} name="sido" defaultValue={filter.sido}>
                <option value="">모든 지역</option>
                {shown.places.map((code) => (
                  <option key={code} value={code}>
                    {SIDO[code] ?? code}
                  </option>
                ))}
              </select>
            </label>
            <label>
              협약 상태
              <select key={filter.state} name="state" defaultValue={filter.state}>
                <option value="">모든 상태</option>
                {Object.entries(AGREEMENTS)
                  .filter(([code]) => n(code) > 0 || code === filter.state || code === 'VALID')
                  .map(([code, { name }]) => (
                    <option key={code} value={code}>
                      {code === 'VALID' ? `${name} (기한 없음 포함)` : name}
                    </option>
                  ))}
              </select>
            </label>
            {filter.sort && <input type="hidden" name="sort" value={filter.sort} />}
            <button className="button primary" type="submit">
              찾기
            </button>
          </Form>
        </div>
        {total === 0 ? (
          <p className="empty">조건에 맞는 기업이 없습니다.</p>
        ) : (
          <Table
            name="참여 기업 목록"
            head={['기업번호', '기업명', '소재지', '협약 상태', '협약 시작일', '협약 종료일', ...(interns ? ['현장실습 건수', '수료 건수'] : [])]}
            sortable={false}
            links={{ 기업번호: link('key'), 기업명: link('name'), '협약 시작일': link('from'), '협약 종료일': link('to'), '현장실습 건수': link('interns', '-interns'), '수료 건수': link('completed', '-completed') }}
          >
            {shown.rows.map((c) => (
              <tr key={c.company_key}>
                <td className="tabular-nums">{c.company_key}</td>
                <th scope="row">{c.name}</th>
                <td>{c.sido_code ? (SIDO[c.sido_code] ?? c.sido_code) : '소재지 미상'}</td>
                <td>
                  <Badge tone={AGREEMENTS[c.state]!.tone} term={AGREEMENTS[c.state]!.name}>
                    {AGREEMENTS[c.state]!.name}
                  </Badge>
                </td>
                <td className="tabular-nums">{c.agreement_from ?? '–'}</td>
                <td className="tabular-nums">
                  {c.agreement_to ?? '–'}
                  {c.state === 'SOON' && <span className="tag">D-{c.days_left}</span>}
                </td>
                {interns && (
                  <>
                    <td className="number">{number(c.interns ?? 0)}</td>
                    <td className="number">{number(c.completed ?? 0)}</td>
                  </>
                )}
              </tr>
            ))}
          </Table>
        )}
      </section>
      <Pager before={page > 1 && to({ page: page - 1 })} after={page < pages && to({ page: page + 1 })} at={`${page} / ${pages}`} />
    </>
  )
}
