import type { Metadata } from 'next'
import { Badge } from '@/components/badge'
import { IndustryNav } from '@/components/industry-nav'
import { PageHead } from '@/components/page-head'
import { Pager } from '@/components/pager'
import { ReleaseStatus } from '@/components/release-status'
import { Table } from '@/components/table'
import { AGREEMENTS, count, list, PAGE, regions, SOON, summary } from '@/lib/companies'
import { asCurrentUser } from '@/lib/current'
import { release } from '@/lib/dashboard'
import { COMPANIES, INDUSTRY, screens } from '@/lib/roles'
import { address, cleanSearch } from '@/lib/search'
import { SIDO } from '@/lib/students'

export const metadata: Metadata = { title: COMPANIES.name }

const number = (n: number) => n.toLocaleString('ko-KR')

export default async function Companies({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const asked = await searchParams
  const found = await asCurrentUser(async (db, user) => {
    if (!screens(user.role).includes(INDUSTRY)) return null
    const status = await release(db)
    if (!status) return null
    if (!status.asOf) return { status }
    const day = status.asOf
    const places = await regions(db)
    const filter = { q: cleanSearch(asked.q), sido: places.find((s) => s === asked.sido) ?? '', state: Object.keys(AGREEMENTS).find((s) => s === asked.state) ?? '' }
    const total = await count(db, day, filter)
    const pages = Math.max(1, Math.ceil(total / PAGE))
    const page = Math.min(pages, Math.max(1, Math.trunc(Number(asked.page)) || 1))
    const interns = user.role === 'PROJECT_STAFF' // 대학 관리자는 학생의 실습 기록을 볼 수 없다
    return { status, shown: { day, places, filter, total, pages, page, interns, states: await summary(db, day), rows: await list(db, day, filter, page, interns) } }
  })
  if (!found)
    return (
      <>
        <h1>{COMPANIES.name}</h1>
        <p className="empty">이 화면은 사업단 담당자와 대학 관리자만 볼 수 있습니다.</p>
      </>
    )

  const { status, shown } = found
  const head = (
    <>
      <IndustryNav />
      <PageHead title={COMPANIES.name} lead="대학과 협약을 맺은 기업의 소재지와 협약 기간을 확인합니다." />
      <ReleaseStatus release={status} />
    </>
  )
  const n = (...states: string[]) => states.reduce((sum, s) => sum + (shown?.states[s] ?? 0), 0)
  if (!shown || n(...Object.keys(AGREEMENTS)) === 0)
    return (
      <>
        {head}
        <p className="empty">아직 받은 협약 기업이 없습니다. 산학협력 실적 파일을 승인해 게시하면 여기에 나타납니다.</p>
      </>
    )

  const { filter, total, page, pages, interns } = shown
  const to = (at: number) => address(COMPANIES.href, { ...filter, page: at })
  const cards = [
    ['전체 협약 기업', n(...Object.keys(AGREEMENTS)), 'main', n('BEFORE') ? `협약 시작 전 ${number(n('BEFORE'))}개 포함` : '받은 실적 파일의 모든 기업'],
    ['협약 유효', n('VALID', 'OPEN'), 'good', `기한 없음 ${number(n('OPEN'))}개 포함`],
    [`만료 임박 (${SOON}일 내)`, n('SOON'), 'warn', '갱신 여부를 확인할 기업'],
    ['협약 만료', n('EXPIRED'), 'crit', '기준일 전에 끝난 협약'],
  ] as const
  return (
    <>
      {head}
      <dl className="stats" aria-label="협약 상태별 기업 수">
        {cards.map(([name, value, tone, note]) => (
          <div key={name} className={tone}>
            <dt>{name}</dt>
            <dd>
              <strong>{number(value)}개</strong>
              <span>{note}</span>
            </dd>
          </div>
        ))}
      </dl>
      <form className="search panel" role="search">
        <label className="grow">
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
        <button className="button primary" type="submit">
          찾기
        </button>
      </form>
      <section className="section-card" aria-labelledby="found">
        <h2 id="found">
          기업 {number(total)}개 {pages > 1 && <span className="scope">{`${pages}쪽 가운데 ${page}쪽`}</span>}
        </h2>
        {total === 0 ? (
          <p className="empty">조건에 맞는 기업이 없습니다.</p>
        ) : (
          <Table name="참여 기업 목록" head={['기업번호', '기업명', '소재지', '협약 상태', '협약 시작일', '협약 종료일', ...(interns ? ['현장실습 건수', '수료 건수'] : [])]}>
            {shown.rows.map((c) => (
              <tr key={c.company_key}>
                <td>{c.company_key}</td>
                <th scope="row">{c.name}</th>
                <td>{c.sido_code ? (SIDO[c.sido_code] ?? c.sido_code) : '소재지 미상'}</td>
                <td>
                  <Badge tone={AGREEMENTS[c.state]!.tone}>{AGREEMENTS[c.state]!.name}</Badge>
                </td>
                <td>{c.agreement_from ?? '–'}</td>
                <td>{c.agreement_to ?? '–'}</td>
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
        <Pager before={page > 1 && to(page - 1)} after={page < pages && to(page + 1)} />
        <p className="help">
          협약 상태는 데이터 기준일 {shown.day}에 판정합니다. 성과 요약의 &lsquo;참여 기업&rsquo; 지표는 협약 기간에 활동이나 현장실습이 있었던 기업만 세므로 이 목록의 수와 다릅니다.
          {interns ? ' 현장실습 건수는 모든 학년도를 더한 값입니다.' : ' 기업별 현장실습 건수는 학생의 기록을 볼 수 있는 사업단 담당자에게만 보입니다.'}
        </p>
      </section>
    </>
  )
}
