import { CircleCheck, CircleX, type LucideIcon, TriangleAlert } from 'lucide-react'
import type { Metadata } from 'next'
import Link from 'next/link'
import { Badge, type Tone } from '@/components/badge'
import { PageHead } from '@/components/page-head'
import { Table } from '@/components/table'
import { TipRow } from '@/components/tip'
import { TabCard } from '@/components/ui/tabs'
import { asCurrentUser } from '@/lib/current'
import { SOURCES } from '@/lib/dashboard'
import { balanced, type Counts, days, FAILURES, FIXES, ITEMS, items, type Publication, publications, REASONS, reasons, type Run, runs, STATUS, STATUS_TONE, TABLES, type YearCount, yearCounts } from '@/lib/operations'
import { OPERATIONS, screens } from '@/lib/roles'

export const metadata: Metadata = { title: OPERATIONS.name }

const TERMS = [
  ['입력', '그 실행이 읽은 행. 적재 + 격리 + 다시 읽은 중복과 맞지 않으면 승인하지 않음'],
  ['적재', '검사를 통과해 집계에 쓰는 행'],
  ['격리', '그 실행에서 새로 찾은, 오류가 있어 집계에서 뺀 행'],
  ['이전 격리', '전에 읽었지만 아직 원천에서 고치지 않은 행'],
  ['다시 읽은 중복', '이미 받은 것과 같아 넘어간 행'],
  ['대조', '입력 = 적재 + 격리 + 다시 읽은 중복인지 확인한 결과'],
  ['원인', '원천에서 직접 고쳐야 하는 행'],
  ['파생', '연결할 학생이나 기업이 격리되어 함께 빠진 행. 원인을 고치면 풀림'],
  ['알 수 없음', '연도가 비었거나 틀린 행'],
  ['원본 위치', '원래 값은 화면에 저장하지 않으므로, 이 위치로 저장된 원본에서 찾음'],
] as const
const HINTS = TERMS.map(([name]) => name)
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

  const { published, list, day } = found
  const header = (
    <PageHead title={OPERATIONS.name} terms={TERMS}>
      {day !== null && (
        <nav className="years" aria-label="기준일">
          {list.map((d) => (
            <Link key={d} href={`/operations?day=${d}`} scroll={false} aria-current={d === day ? 'page' : undefined}>
              {d}
            </Link>
          ))}
        </nav>
      )}
    </PageHead>
  )
  if (found.day === null)
    return (
      <>
        {header}
        <Published rows={published} />
        <p className="empty">실행 이력이 없습니다. 처음 게시하면 여기에 나타납니다.</p>
      </>
    )

  const { runs: all, years, reasons: why, items: wrong } = found
  const universities = [...new Set(all.map((r) => r.university))]
  const many = published.length > 1 // 데이터 운영자. 대학 관리자에게는 늘 같은 대학 이름을 적지 않는다
  const place = (university: string) => many && <th scope="row">{university}</th>
  // 그날 마지막으로 검증한 취업 등록. 도중에 실패한 실행에는 건수가 없다
  const employment = universities.map((university) => {
    const run = all.find((r) => r.university === university && r.source_code === 'EMPLOYMENT' && r.read_count !== null)
    return { university, own: years.filter((y) => y.run_id === run?.run_id) }
  })
  if (employment.length > 1 && employment.every((e) => e.own.length)) employment.push({ university: '모든 대학', own: total(employment.flatMap((e) => e.own)) })
  const quarantined = why.reduce((n, r) => n + r.count, 0)
  // 원천마다 그날 마지막으로 검증한 실행 가운데 격리 목록이 없는 것
  const checked = all.filter((r) => r.read_count !== null)
  const unlisted = checked.filter((r) => r.carried === null && r === checked.find((c) => c.university === r.university && c.source_code === r.source_code))
  // 손볼 것이 먼저 보이게 한다: 실패, 중단, 실행 중, 승인
  const latest = all.filter((r) => r.latest).toSorted((a, b) => ORDER.indexOf(a.status) - ORDER.indexOf(b.status))
  const wide = !why.length && !unlisted.length
  const Name = many ? 'td' : 'th'
  return (
    <>
      {header}
      <div className={many ? 'grid gap-3.5 lg:grid-cols-2' : 'grid gap-3.5'}>
        {published.map((p) => (
          <Health key={p.university} place={p} runs={latest.filter((r) => r.university === p.university)} wrong={why.filter((r) => r.university === p.university).reduce((n, r) => n + r.count, 0)} named={many} />
        ))}
      </div>
      {!wide && (
        <section className="section-card" aria-labelledby="reasons">
          <div className="card-head">
            <TipRow id="reasons" tip="원천마다 마지막으로 검증한 실행에서 아직 풀리지 않은 모든 행입니다. 사유를 가리키면 고칠 것이 보입니다. 원천에서 고치면 다음 수집 때 자동으로 풀립니다.">
              <h2 id="reasons">격리 사유</h2>
            </TipRow>
            {quarantined > 0 && <span className="scope">{number(quarantined)}행</span>}
          </div>
          {why.length > 0 && (
            <Table name="격리 사유" head={[...(many ? ['대학'] : []), '표', '열', '사유', '구분', '건수']}>
              {why.map((r) => (
                <tr key={[r.university, r.source_table, r.column_name, r.reason_code, r.is_derived].join()}>
                  {place(r.university)}
                  <Name>{TABLES[r.source_table] ?? r.source_table}</Name>
                  <td>{r.column_name ?? '–'}</td>
                  <td>
                    <span data-hint={FIXES[r.reason_code]}>{REASONS[r.reason_code] ?? r.reason_code}</span>
                  </td>
                  <td>
                    <Badge tone={r.is_derived ? 'mute' : 'warn'} term={r.is_derived ? '파생' : '원인'}>
                      {r.is_derived ? '파생' : '원인'}
                    </Badge>
                  </td>
                  <td className="number">{number(r.count)}</td>
                </tr>
              ))}
            </Table>
          )}
          {unlisted.length > 0 && <p className="empty thin">격리 목록을 아직 올리지 못한 원천이 있습니다: {unlisted.map((r) => `${r.university} ${names([r.source_code])}`).join(', ')}</p>}
        </section>
      )}
      <section className="section-card" aria-labelledby="sources">
        <div className="card-head">
          <h2 id="sources">원천별 상태</h2>
          {wide && <span className="scope">격리된 행이 없습니다.</span>}
        </div>
        <Table name="원천별 상태" head={[...(many ? ['대학'] : []), '원천', '상태', '적재', '격리', '이전 격리']} terms={HINTS}>
          {latest.map((r) => (
            <tr key={r.run_id}>
              {place(r.university)}
              <Name>{SOURCES[r.source_code] ?? r.source_code}</Name>
              <td>
                <State run={r} />
              </td>
              <td className="number">{number(r.valid_count)}</td>
              <td className="number">{number(r.quarantined_count)}</td>
              <td className="number">{number(r.carried)}</td>
            </tr>
          ))}
        </Table>
      </section>
      <TabCard
        label="실행 기록"
        tabs={[
          ...(quarantined
            ? [
                {
                  id: 'items',
                  name: '격리한 행',
                  content: (
                    <>
                      <Table name="격리한 행" head={[...(many ? ['대학'] : []), '표', '원천 번호', '열', '사유', '원본 위치']} terms={HINTS}>
                        {wrong.map((i) => (
                          <tr key={[i.university, i.source_table, i.raw_run_id, i.row_no].join()}>
                            {place(i.university)}
                            <Name>{TABLES[i.source_table] ?? i.source_table}</Name>
                            <td>{i.source_record_id ?? '–'}</td>
                            <td>{i.column_name ?? '–'}</td>
                            <td>
                              <span data-hint={FIXES[i.reason_code]}>{REASONS[i.reason_code] ?? i.reason_code}</span>
                            </td>
                            <td>
                              {i.raw_run_id} {number(i.row_no)}행
                            </td>
                          </tr>
                        ))}
                      </Table>
                      <p className="mt-3 text-[13px] text-muted">
                        전체 {number(quarantined)}행{quarantined > ITEMS && ` 가운데 ${ITEMS}행`}
                      </p>
                    </>
                  ),
                },
              ]
            : []),
          {
            id: 'years',
            name: '취업 조사연도별',
            content: (
              <Table name="취업 등록의 조사연도별 건수" head={[...(many ? ['대학'] : []), '조사연도', ...COUNT_HEAD]} terms={HINTS}>
                {employment.map(({ university, own }) =>
                  own.length ? (
                    own.map((y) => (
                      <tr key={`${university}${y.survey_year}`}>
                        {place(university)}
                        <Name>{y.survey_year === null ? <span data-term="알 수 없음">알 수 없음</span> : `${y.survey_year}년`}</Name>
                        <CountCells counts={y} />
                      </tr>
                    ))
                  ) : (
                    <tr key={university}>
                      {place(university)}
                      <td colSpan={6} className="absent">
                        기록 없음
                      </td>
                    </tr>
                  ),
                )}
              </Table>
            ),
          },
          {
            id: 'runs',
            name: '실행 기록 전체',
            content: universities.map((university) => (
              <section key={university} className="mb-5 last:mb-0" aria-label={`${university} 실행 기록`}>
                {many && <h3 className="mb-2">{university}</h3>}
                <RunTable name={`${university} 실행 기록`} runs={all.filter((r) => r.university === university)} />
              </section>
            )),
          },
          { id: 'published', name: '게시 상태', content: <Published rows={published} /> },
        ]}
      />
    </>
  )
}

const ORDER = ['FAILED', 'BLOCKED', 'RUNNING', 'ACCEPTED']

/** 대학 하나의 결론 한 줄과 그날의 건수 */
function Health({ place, runs, wrong, named }: { place: Publication; runs: Run[]; wrong: number; named: boolean }) {
  const failed = runs.filter((r) => r.status === 'FAILED' || r.status === 'BLOCKED')
  const sum = (name: 'read_count' | 'valid_count' | 'reread_count') => runs.reduce((n, r) => n + (r[name] ?? 0), 0)
  const [tone, Icon, title]: [Tone, LucideIcon, string] = failed.length
    ? ['crit', CircleX, `수집하지 못한 원천 ${failed.length}개: ${names(failed.map((r) => r.source_code))}`]
    : !runs.length
      ? ['mute', TriangleAlert, '이날의 실행이 없습니다']
      : wrong
        ? ['warn', TriangleAlert, `수집 정상, 확인할 행 ${number(wrong)}개`]
        : ['good', CircleCheck, '수집 정상, 확인할 행 없음']
  return (
    <section className={`health section-card flex flex-wrap items-center gap-x-4 gap-y-3 ${tone}`} aria-label={`${place.university} 상태`}>
      <span className="grid size-10 flex-none place-items-center rounded-full bg-tone-soft text-tone">
        <Icon size={20} aria-hidden="true" />
      </span>
      <div className="min-w-0 flex-1 basis-52">
        <h2>
          {named && `${place.university} `}
          {title}
        </h2>
        <p className="text-[13px] text-muted">
          {place.as_of ? `화면에 보이는 자료: ${place.as_of} 기준` : '아직 게시한 자료가 없습니다'}
          {place.status === 'FAILED' && `, ${place.attempt} 갱신 실패`}
        </p>
      </div>
      <dl className="facts flex flex-wrap gap-x-6 gap-y-1 text-right">
        {(
          [
            ['입력', sum('read_count')],
            ['적재', sum('valid_count')],
            ['다시 읽은 중복', sum('reread_count')],
            ['확인할 행', wrong],
          ] as const
        ).map(([name, n]) => (
          <div key={name} data-term={name}>
            <dt className="text-xs text-muted">{name}</dt>
            <dd className="text-lg font-bold tabular-nums">{number(n)}</dd>
          </div>
        ))}
      </dl>
    </section>
  )
}

const Published = ({ rows }: { rows: Publication[] }) => (
  <Table name="게시 상태" head={['대학', '보이는 기준일', '게시 시각', '마지막 시도', '결과']}>
    {rows.map((p) => (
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
)

const State = ({ run: r }: { run: Run }) => (
  <>
    <Badge tone={STATUS_TONE[r.status] ?? 'mute'}>{STATUS[r.status] ?? r.status}</Badge>
    {r.error_code && `: ${FAILURES[r.error_code] ?? r.error_code}`}
    {r.status === 'BLOCKED' && ': 기준 초과, 승인 필요'}
  </>
)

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

/** 그날의 모든 실행. 숫자가 맞지 않을 때 원인을 좇는 데 쓴다 */
function RunTable({ name, runs }: { name: string; runs: Run[] }) {
  return (
    <Table name={name} head={['원천', '상태', ...COUNT_HEAD, '이전 격리', '시작', '걸린 시간', '실행 번호']} terms={HINTS}>
      {runs.map((r) => (
        <tr key={r.run_id}>
          <th scope="row">
            {SOURCES[r.source_code] ?? r.source_code}
            {r.published && <span className="tag">게시에 사용</span>}
          </th>
          <td>
            <State run={r} />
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
