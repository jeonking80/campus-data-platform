import type { Metadata } from 'next'
import Link from 'next/link'
import { IndustryNav } from '@/components/industry-nav'
import { Rates } from '@/components/metric'
import { PageHead } from '@/components/page-head'
import { Goals } from '@/components/progress'
import { TipRow } from '@/components/tip'
import { expiring } from '@/lib/companies'
import { asCurrentUser } from '@/lib/current'
import { release } from '@/lib/dashboard'
import { progress, SHOWN } from '@/lib/industry'
import { METRICS, type MetricCode, parts, show, versus } from '@/lib/metrics'
import { COMPANIES, INDUSTRY, screens } from '@/lib/roles'
import { SIDO } from '@/lib/students'

export const metadata: Metadata = { title: INDUSTRY.name }

const SEGMENTS = [
  { key: 'INTERN', name: '현장실습 참여' },
  { key: 'NO_INTERN', name: '현장실습 미참여' },
]
const TERMS = [
  ['달성', '달성률 100% 이상. 이 서비스가 정한 기준이며 공식 평가 기준이 아님'],
  ['진행', '달성률 80% 이상 100% 미만'],
  ['미달 주의', '달성률 80% 미만'],
  ['기준연도 대비', '사업을 시작한 해의 값에서 얼마나 늘거나 줄었는지. 괄호는 차이. 진행 중인 해는 아직 다 채운 값이 아님'],
  ['진행 중, 잠정', '학년도나 조사기준일(12월 31일)이 끝나지 않아 실적이 더 바뀔 수 있음. 달성률은 연말 실적을 예측한 값이 아님'],
  ['사업용 가중 취업률', '지역 내 취업을 70%, 지역 외 취업을 30%로 셈하는 지표. 모두 지역 안에 취업해도 최대 70%이며, 취업률과 다른 값'],
  ['계산 불가', '목표값이 없거나 0, 목표를 정한 산식의 버전이 다름, 또는 실적을 계산할 자료가 없음'],
  ['비공개', '인원이 적어 개인을 알아낼 수 있어 숨긴 값'],
] as const

export default async function Industry({ searchParams }: { searchParams: Promise<{ year?: string | string[] }> }) {
  const asked = Number((await searchParams).year)
  const found = await asCurrentUser(async (db, user) => {
    if (!screens(user.role).includes(INDUSTRY)) return null
    const status = await release(db)
    return status && { status, rows: await progress(db), soon: status.asOf ? await expiring(db, status.asOf) : [] }
  })
  if (!found)
    return (
      <>
        <h1>{INDUSTRY.name}</h1>
        <p className="empty">이 화면은 사업단 담당자와 대학 관리자만 볼 수 있습니다.</p>
      </>
    )

  const { status, rows, soon } = found
  const years = [...new Set(rows.map((r) => r.ref_year))]
  const year = years.includes(asked) ? asked : years[0]
  const now = rows.filter((r) => r.ref_year === year)
  const all = now.filter((r) => r.segment === '*')
  const goals = all.filter((r) => r.target_state !== 'NONE')
  const others = all.filter((r) => r.target_state === 'NONE' && (SHOWN as string[]).includes(r.metric_code))
  const jobs = (key = '*') => now.find((r) => r.metric_code === 'EMP_RATE' && r.segment === key)
  const heading = (
    <div className="card-head">
      <TipRow id="goals" tip="지표를 누르면 분자와 분모, 값을 만든 파일까지 볼 수 있습니다. 목표는 산학협력 실적 파일의 '사업목표' 시트에서 옵니다. 막대의 금은 80%(점선)와 100%(실선)입니다.">
        <h2 id="goals">목표 대비 실적</h2>
      </TipRow>
    </div>
  )
  return (
    <>
      <PageHead title={INDUSTRY.name} tabs={<IndustryNav />} release={status} version={rows[0]?.formula_version} terms={TERMS}>
        {year !== undefined && (
          <nav className="years" aria-label="연도">
            {years.map((y) => (
              <Link key={y} href={`/industry?year=${y}`} scroll={false} aria-current={y === year ? 'page' : undefined}>
                {y}년
              </Link>
            ))}
          </nav>
        )}
      </PageHead>
      {year === undefined ? (
        <p className="empty">보여줄 실적이 없습니다. 처음 게시하면 여기에 나타납니다.</p>
      ) : (
        <>
          {goals.length ? (
            <Goals key={year} rows={goals}>
              {heading}
            </Goals>
          ) : (
            <section className="section-card" aria-labelledby="goals">
              {heading}
              <p className="empty">{status.industryReceivedAt ? '이 연도에는 정한 목표가 없습니다.' : '승인된 산학협력 실적 파일이 없어 목표와 비교할 수 없습니다.'}</p>
            </section>
          )}
          <div className="grid grid-cols-[minmax(0,1fr)] gap-3.5 lg:grid-cols-2">
            {jobs('INTERN') && (
              <section className="section-card" aria-labelledby="interns">
                <div className="card-head">
                  <TipRow id="interns" tip="두 집단의 차이이며 실습의 효과를 뜻하지 않습니다. 취업 의지가 높은 학생이 더 많이 참여했을 수 있습니다.">
                    <h2 id="interns">
                      현장실습 참여 여부별 취업률 <span className="scope">{year}년 졸업자</span>
                    </h2>
                  </TipRow>
                </div>
                <Rates head="집단" code="EMP_RATE" groups={SEGMENTS} rowOf={jobs} />
              </section>
            )}
            {soon.length > 0 && (
              <section className="section-card" aria-labelledby="soon">
                <div className="card-head">
                  <h2 id="soon">곧 끝나는 협약</h2>
                  <Link className="button ghost small -my-1" href={`${COMPANIES.href}?state=SOON`} prefetch={false}>
                    모두 보기
                  </Link>
                </div>
                <ul className="grid gap-1">
                  {soon.map((c) => (
                    <li key={c.company_key} className="flex items-center gap-3 rounded-lg py-1.5">
                      <span className="badge warn">D-{c.days_left}</span>
                      <span className="min-w-0 truncate font-semibold">{c.name}</span>
                      <span className="text-[13px] text-muted">{SIDO[c.sido_code ?? ''] ?? '소재지 미상'}</span>
                      <span className="ml-auto flex-none text-[13px] text-muted tabular-nums">{c.agreement_to}</span>
                    </li>
                  ))}
                </ul>
              </section>
            )}
          </div>
          {others.length > 0 && (
            <section aria-labelledby="others">
              <h2 id="others" className="mb-2">
                목표를 정하지 않은 지표
              </h2>
              <div className="grid grid-cols-2 gap-2.5 lg:grid-cols-4">
                {others.map((r) => {
                  const code = r.metric_code as MetricCode
                  const shown = show(code, r)
                  const last = versus(
                    code,
                    r,
                    rows.find((b) => b.metric_code === code && b.segment === '*' && b.ref_year === r.ref_year - 1),
                  )
                  return (
                    <article key={code} className="tile relative rounded-xl border border-line bg-surface px-4 py-3 transition-shadow hover:shadow-pop" aria-label={METRICS[code].name} data-hint={parts(code, r) ?? undefined}>
                      <h3 className="font-medium">
                        <Link className="text-muted after:absolute after:inset-0" href={`/industry/${code}?year=${year}`} prefetch={false}>
                          {METRICS[code].name}
                        </Link>
                      </h3>
                      <p className={shown.kind === 'OK' ? 'text-xl font-bold tabular-nums' : 'absent leading-7 font-semibold'}>{shown.text}</p>
                      <p className={`min-h-[18px] text-xs text-muted ${last?.trend ?? ''}`}>{last?.text}</p>
                    </article>
                  )
                })}
              </div>
            </section>
          )}
        </>
      )}
    </>
  )
}
