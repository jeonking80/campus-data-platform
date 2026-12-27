import type { Metadata } from 'next'
import Link from 'next/link'
import { redirect } from 'next/navigation'
import { TrendChart } from '@/components/charts'
import { Rates, MetricTable, Tile } from '@/components/metric'
import { PageHead } from '@/components/page-head'
import { ReleaseStatus } from '@/components/release-status'
import { asCurrentUser } from '@/lib/current'
import { metrics, release } from '@/lib/dashboard'
import { type MetricCode, PERIOD, PERIOD_HELP, show } from '@/lib/metrics'
import { DASHBOARD, screens } from '@/lib/roles'

export const metadata: Metadata = { title: '통합 대시보드' }

const EMPLOYMENT: MetricCode[] = ['EMP_RATE', 'EMP_INFO_RATE', 'LOCAL_SETTLE_RATE']
const EDUCATION: MetricCode[] = ['LMS_COMPLETION_RATE', 'PROGRAM_PART_RATE', 'PROGRAM_COMPLETION_RATE']
const INDUSTRY: MetricCode[] = ['COMPANY_COUNT', 'INTERN_STUDENTS']
const QUALITY: MetricCode[] = ['UNREGISTERED_COUNT', 'QUARANTINED_COUNT', 'SIDO_UNKNOWN_COUNT']

export default async function Dashboard({ searchParams }: { searchParams: Promise<{ year?: string | string[] }> }) {
  const asked = Number((await searchParams).year)
  const [status, data, first] = await asCurrentUser(async (db, user) => [await release(db), await metrics(db), screens(user.role)[0]] as const)
  if (first && first !== DASHBOARD) redirect(first.href)
  if (!first || !status)
    return (
      <>
        <h1>{DASHBOARD.name}</h1>
        <p className="empty">볼 수 있는 화면이 없습니다.</p>
      </>
    )

  const year = data.years.includes(asked) ? asked : data.years[0]
  const department = data.scope.name // 교수에게만 있다. 대학 단위로만 계산하는 지표는 '데이터 없음'이 아니라 아예 보여주지 않는다
  const employment = EMPLOYMENT.filter((c) => !department || data.rows.some((r) => r.metric_code === c))
  return (
    <>
      <PageHead
        title={
          <>
            통합 대시보드{department && <span className="scope"> {department}</span>}
          </>
        }
        lead="취업, 교육, 산학협력 성과를 한 화면에서 확인합니다."
      >
        {year !== undefined && (
          <nav className="years" aria-label="연도">
            {data.years.map((y) => (
              <Link key={y} href={`/dashboard?year=${y}`} aria-current={y === year ? 'page' : undefined}>
                {y}년
              </Link>
            ))}
          </nav>
        )}
      </PageHead>
      <ReleaseStatus release={status} version={data.version} />
      {year === undefined ? (
        <p className="empty">보여줄 지표가 없습니다. 처음 게시하면 여기에 나타납니다.</p>
      ) : (
        <>
          <Group id="employment" title="취업" scope={`${year}년 졸업자`} state={data.row('EMP_RATE', year)?.period_state}>
            {employment.map((c) => (
              <Tile key={c} code={c} row={data.row(c, year)} />
            ))}
          </Group>
          <Group id="education" title="교육" scope={`${year}학년도`} state={data.row('LMS_COMPLETION_RATE', year)?.period_state}>
            {EDUCATION.map((c) => (
              <Tile key={c} code={c} row={data.row(c, year)} />
            ))}
          </Group>
          {!department && (
            <>
              <Group id="industry" title="산학협력" scope={`${year}학년도`} state={data.row('COMPANY_COUNT', year)?.period_state}>
                {INDUSTRY.map((c) => (
                  <Tile key={c} code={c} row={data.row(c, year)} />
                ))}
              </Group>

              <section className="section-card" aria-labelledby="by-department">
                <h2 id="by-department">학과별 취업률</h2>
                <Rates code="EMP_RATE" departments={data.departments(['EMP_RATE'], year)} rowOf={(d) => data.row('EMP_RATE', year, d)} />
              </section>
              <section className="section-card" aria-labelledby="learning">
                <h2 id="learning">학과별 교육 이수 현황</h2>
                <MetricTable head="학과" codes={EDUCATION} lines={data.departments(EDUCATION, year).map((d) => ({ ...d, rowOf: (c) => data.row(c, year, d.key) }))} />
              </section>
            </>
          )}
          <section className="section-card" aria-labelledby="by-year">
            <h2 id="by-year">졸업연도별 취업 지표</h2>
            <TrendChart codes={employment} years={data.years} rowOf={(c, y) => data.row(c, y)} />
            <MetricTable
              head="졸업연도"
              codes={employment}
              lines={data.years.map((y) => ({ key: String(y), name: `${y}년`, note: PERIOD[data.row('EMP_RATE', y)?.period_state ?? 'FINAL'], rowOf: (c) => data.row(c, y) }))}
            />
          </section>
          {!department && (
            <section className="section-card" aria-labelledby="quality">
              <h2 id="quality">취업 통계에서 확인이 필요한 인원</h2>
              <MetricTable
                head="졸업연도"
                codes={QUALITY}
                lines={data.years.map((y) => ({ key: String(y), name: `${y}년`, note: PERIOD[data.row('UNREGISTERED_COUNT', y)?.period_state ?? 'FINAL'], rowOf: (c) => data.row(c, y) }))}
              />
              <p className="help">
                미상은 취업자로 세지 않고 분모에는 남깁니다. 이와 별도로 학적 자료의 오류로 집계에서 빠진 졸업자(졸업자 격리)는 모든 연도를 합해{' '}
                <strong>{show('GRAD_QUARANTINED_COUNT', data.row('GRAD_QUARANTINED_COUNT', 0)).text}</strong>입니다.
              </p>
            </section>
          )}

          <section className="section-card" aria-labelledby="terms">
            <h2 id="terms">표시의 뜻</h2>
            <dl className="terms">
              <dt>비공개</dt>
              <dd>인원이 적어 개인을 알아낼 수 있거나, 다른 숫자에서 거꾸로 계산할 수 있어 숨긴 값</dd>
              <dt>계산 불가</dt>
              <dd>분모가 0이거나, 지난 학년도의 재학생 명부처럼 계산에 필요한 자료가 없는 값</dd>
              <dt>데이터 없음</dt>
              <dd>그 연도에 셀 자료가 없음. 0과 다름</dd>
              <dt>잠정, 진행 중</dt>
              <dd>조사기준일(12월 31일)이나 학년도가 끝나지 않아 값이 더 바뀔 수 있음</dd>
            </dl>
          </section>
        </>
      )}
    </>
  )
}

function Group({ id, title, scope, state, children }: { id: string; title: string; scope: string; state: keyof typeof PERIOD | null | undefined; children: React.ReactNode }) {
  const note = state && PERIOD[state]
  return (
    <section className={`group ${id}`} aria-labelledby={id}>
      <h2 id={id}>
        {title} <span className="scope">{scope}</span>
        {note && <span className="tag">{note}</span>}
      </h2>
      {state && PERIOD_HELP[state] && <p className="help">{PERIOD_HELP[state]}</p>}
      <div className="tiles">{children}</div>
    </section>
  )
}
