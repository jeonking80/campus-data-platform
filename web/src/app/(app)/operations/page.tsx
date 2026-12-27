import type { Metadata } from 'next'
import Link from 'next/link'
import { Badge } from '@/components/badge'
import { PageHead } from '@/components/page-head'
import { Table } from '@/components/table'
import { asCurrentUser } from '@/lib/current'
import { SOURCES } from '@/lib/dashboard'
import { balanced, type Counts, days, FAILURES, ITEMS, items, publications, REASONS, reasons, type Run, runs, STATUS, STATUS_TONE, TABLES, type YearCount, yearCounts } from '@/lib/operations'
import { OPERATIONS, screens } from '@/lib/roles'

export const metadata: Metadata = { title: OPERATIONS.name }

const time = new Intl.DateTimeFormat('ko-KR', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23', timeZone: 'Asia/Seoul' })
const number = (n: number | null) => (n === null ? '–' : n.toLocaleString('ko-KR'))
const names = (sources: string[]) => sources.map((s) => SOURCES[s] ?? s).join(', ')

function duration(seconds: number | null): string {
  if (seconds === null) return '–'
  const whole = Math.round(seconds)
  return whole < 60 ? `${whole}초` : `${Math.floor(whole / 60)}분 ${whole % 60}초`
}

export default async function Operations({ searchParams }: { searchParams: Promise<{ day?: string | string[] }> }) {
  const asked = (await searchParams).day
  const found = await asCurrentUser(async (db, user) => {
    if (!screens(user.role).includes(OPERATIONS)) return null
    const list = await days(db)
    const day = list.find((d) => d === asked) ?? list[0]
    const published = await publications(db)
    if (!day) return { published, list, day: null }
    return { published, list, day, runs: await runs(db, day), years: await yearCounts(db, day), reasons: await reasons(db, day), items: await items(db, day) }
  })
  if (!found)
    return (
      <>
        <h1>{OPERATIONS.name}</h1>
        <p className="empty">이 화면은 대학 관리자와 데이터 운영자만 볼 수 있습니다.</p>
      </>
    )

  const universities = [...new Set(found.runs?.map((r) => r.university))]
  // 그날 마지막으로 검증한 취업 등록. 도중에 실패한 실행에는 건수가 없다
  const employment = universities.map((university) => {
    const run = found.runs?.find((r) => r.university === university && r.source_code === 'EMPLOYMENT' && r.read_count !== null)
    return { university, own: found.years?.filter((y) => y.run_id === run?.run_id) ?? [] }
  })
  if (employment.length > 1 && employment.every((e) => e.own.length)) employment.push({ university: '모든 대학', own: total(employment.flatMap((e) => e.own)) })
  const quarantined = found.reasons?.reduce((n, r) => n + r.count, 0) ?? 0
  // 원천마다 그날 마지막으로 검증한 실행 가운데 격리 목록이 없는 것
  const checked = found.runs?.filter((r) => r.read_count !== null) ?? []
  const unlisted = checked.filter((r) => r.carried === null && r === checked.find((c) => c.university === r.university && c.source_code === r.source_code))

  return (
    <>
      <PageHead title={OPERATIONS.name} lead="매일 모은 데이터가 빠짐없이 들어왔는지, 격리한 행은 왜 격리했는지 확인합니다.">
        {found.day !== null && (
          <nav className="years" aria-label="기준일">
            {found.list.map((d) => (
              <Link key={d} href={`/operations?day=${d}`} aria-current={d === found.day ? 'page' : undefined}>
                {d}
              </Link>
            ))}
          </nav>
        )}
      </PageHead>
      <section className="section-card" aria-labelledby="published">
        <h2 id="published">게시 상태</h2>
        <Table name="게시 상태" head={['대학', '보이는 기준일', '게시 시각', '마지막 시도', '결과']}>
          {found.published.map((p) => (
            <tr key={p.university}>
              <th scope="row">{p.university}</th>
              <td>{p.as_of ?? '데이터 없음'}</td>
              <td>{p.published_at ? time.format(p.published_at) : '–'}</td>
              <td>{p.attempt ? `${p.attempt} 기준` : '–'}</td>
              <td>
                {p.status === 'SUCCEEDED' && <Badge tone="good">게시함</Badge>}
                {p.status === 'FAILED' && <Badge tone="crit">갱신 실패: {names(p.failed ?? [])}</Badge>}
                {!p.status && <Badge tone="mute">게시한 적 없음</Badge>}
              </td>
            </tr>
          ))}
        </Table>
      </section>

      {found.day === null ? (
        <p className="empty">실행 이력이 없습니다. 처음 게시하면 여기에 나타납니다.</p>
      ) : (
        <>
          {universities.map((university) => (
            <section key={university} className="section-card" aria-label={`${university} 원천별 실행`}>
              <h2>
                {university} <span className="scope">{found.day} 원천별 실행</span>
              </h2>
              <Runs name={`${university} 원천별 실행`} runs={found.runs.filter((r) => r.university === university)} />
            </section>
          ))}
          <p className="help">
            입력은 그 실행이 읽은 행입니다. <strong>입력 = 적재 + 격리 + 다시 읽은 중복</strong>이 맞지 않으면 승인하지 않습니다. &lsquo;이전 격리&rsquo;는 전에 읽었지만 아직 해결되지 않은 것으로, 이번에 새로 격리한 건수에는 들어 있지 않습니다.
          </p>

          <section className="section-card" aria-labelledby="by-year">
            <h2 id="by-year">취업 등록의 조사연도별 건수</h2>
            <Table name="취업 등록의 조사연도별 건수" head={['대학', '조사연도', ...COUNT_HEAD]}>
              {employment.map(({ university, own }) =>
                own.length ? (
                  own.map((y) => (
                    <tr key={`${university}${y.survey_year}`}>
                      <th scope="row">{university}</th>
                      <td>{y.survey_year === null ? '알 수 없음' : `${y.survey_year}년`}</td>
                      <CountCells counts={y} />
                    </tr>
                  ))
                ) : (
                  <tr key={university}>
                    <th scope="row">{university}</th>
                    <td colSpan={6} className="absent">
                      기록 없음
                    </td>
                  </tr>
                ),
              )}
            </Table>
            <p className="help">그날 마지막으로 검증한 실행의 건수입니다. 파일 하나에 여러 조사연도가 들어 있습니다. 연도가 비었거나 틀린 행은 &lsquo;알 수 없음&rsquo;으로 셉니다.</p>
          </section>

          <section className="section-card" aria-labelledby="reasons">
            <h2 id="reasons">격리 사유</h2>
            {found.reasons.length ? (
              <>
                <Table name="격리 사유" head={['대학', '표', '열', '사유', '구분', '건수']}>
                  {found.reasons.map((r) => (
                    <tr key={[r.university, r.source_table, r.column_name, r.reason_code, r.is_derived].join()}>
                      <th scope="row">{r.university}</th>
                      <td>{TABLES[r.source_table] ?? r.source_table}</td>
                      <td>{r.column_name ?? '–'}</td>
                      <td>{REASONS[r.reason_code] ?? r.reason_code}</td>
                      <td>
                        <Badge tone={r.is_derived ? 'mute' : 'warn'}>{r.is_derived ? '파생' : '원인'}</Badge>
                      </td>
                      <td className="number">{number(r.count)}</td>
                    </tr>
                  ))}
                </Table>
                <p className="help">그날 원천마다 마지막으로 검증한 실행에서 해결되지 않은 모든 행입니다. 파생은 연결할 학생이나 기업이 격리되어 함께 격리된 행이며, 원인을 고치면 풀립니다.</p>
                <details>
                  <summary>격리한 행 보기</summary>
                  <Table name="격리한 행" head={['대학', '표', '원천 번호', '열', '사유', '원본 위치']}>
                    {found.items.map((i) => (
                      <tr key={[i.university, i.source_table, i.raw_run_id, i.row_no].join()}>
                        <th scope="row">{i.university}</th>
                        <td>{TABLES[i.source_table] ?? i.source_table}</td>
                        <td>{i.source_record_id ?? '–'}</td>
                        <td>{i.column_name ?? '–'}</td>
                        <td>{REASONS[i.reason_code] ?? i.reason_code}</td>
                        <td>
                          {i.raw_run_id} {number(i.row_no)}행
                        </td>
                      </tr>
                    ))}
                  </Table>
                  <p className="help">
                    전체 {number(quarantined)}행{quarantined > ITEMS ? ` 가운데 ${ITEMS}행까지만 보여줍니다` : '입니다'}. 원래 값과 학번은 저장하지 않으며, 원본 위치로 저장된 원본에서 찾습니다.
                  </p>
                </details>
              </>
            ) : (
              !unlisted.length && <p className="empty">격리된 행이 없습니다.</p>
            )}
            {unlisted.length > 0 && <p className="empty">격리 목록을 아직 올리지 못한 원천이 있습니다: {unlisted.map((r) => `${r.university} ${names([r.source_code])}`).join(', ')}</p>}
          </section>
        </>
      )}
    </>
  )
}

/** 여러 대학의 건수를 조사연도마다 더한다. 연도를 알 수 없는 행은 마지막에 */
function total(all: YearCount[]): YearCount[] {
  const years = [...new Set(all.map((y) => y.survey_year))].sort((a, b) => (b ?? 0) - (a ?? 0))
  return years.map((survey_year) => {
    const sum = (name: keyof Counts) => all.filter((y) => y.survey_year === survey_year).reduce((n, y) => n + (y[name] ?? 0), 0)
    return { run_id: '', survey_year, read_count: sum('read_count'), valid_count: sum('valid_count'), quarantined_count: sum('quarantined_count'), reread_count: sum('reread_count') }
  })
}

const COUNT_HEAD = ['입력', '적재', '격리', '다시 읽은 중복', '대조']

function CountCells({ counts }: { counts: Counts }) {
  const ok = balanced(counts)
  return (
    <>
      {[counts.read_count, counts.valid_count, counts.quarantined_count, counts.reread_count].map((n, i) => (
        <td key={COUNT_HEAD[i]} className="number">
          {number(n)}
        </td>
      ))}
      <td>{ok === null ? '–' : <Badge tone={ok ? 'good' : 'crit'}>{ok ? '맞음' : '맞지 않음'}</Badge>}</td>
    </>
  )
}

/** 원천마다 마지막 실행과 게시에 쓴 실행을 보여주고, 나머지는 접어 둔다 */
function Runs({ name, runs }: { name: string; runs: Run[] }) {
  const main = runs.filter((r) => r.latest || r.published)
  const older = runs.filter((r) => !main.includes(r))
  return (
    <>
      <RunTable name={name} runs={main} />
      {older.length > 0 && (
        <details>
          <summary>이전 실행 {older.length}건 보기</summary>
          <RunTable name={name.replace('원천별', '이전')} runs={older} />
        </details>
      )}
    </>
  )
}

function RunTable({ name, runs }: { name: string; runs: Run[] }) {
  return (
    <Table name={name} head={['원천', '상태', ...COUNT_HEAD, '이전 격리', '시작', '걸린 시간', '실행 번호']}>
      {runs.map((r) => (
        <tr key={r.run_id}>
          <th scope="row">
            {SOURCES[r.source_code] ?? r.source_code}
            {r.published && <span className="tag">게시에 사용</span>}
          </th>
          <td>
            <Badge tone={STATUS_TONE[r.status] ?? 'mute'}>{STATUS[r.status] ?? r.status}</Badge>
            {r.error_code && `: ${FAILURES[r.error_code] ?? r.error_code}`}
            {r.status === 'BLOCKED' && ': 기준 초과, 승인 필요'}
          </td>
          <CountCells counts={r} />
          <td className="number">{number(r.carried)}</td>
          <td>{time.format(r.started_at)}</td>
          <td className="number">{duration(r.seconds)}</td>
          <td>{r.run_id}</td>
        </tr>
      ))}
    </Table>
  )
}
