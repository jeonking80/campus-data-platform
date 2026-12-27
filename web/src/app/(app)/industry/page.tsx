import type { Metadata } from 'next'
import Link from 'next/link'
import { IndustryNav } from '@/components/industry-nav'
import { LEVEL_TONE, StatusMixBar } from '@/components/charts'
import { Rates, Tile } from '@/components/metric'
import { nameOf, ProgressTable } from '@/components/progress'
import { PageHead } from '@/components/page-head'
import { ReleaseStatus } from '@/components/release-status'
import { asCurrentUser } from '@/lib/current'
import { release } from '@/lib/dashboard'
import { LEVELS, progress, SHOWN } from '@/lib/industry'
import type { MetricCode } from '@/lib/metrics'
import { INDUSTRY, screens } from '@/lib/roles'

export const metadata: Metadata = { title: INDUSTRY.name }

const SEGMENTS = [
  { key: 'INTERN', name: '현장실습 참여' },
  { key: 'NO_INTERN', name: '현장실습 미참여' },
]

export default async function Industry({ searchParams }: { searchParams: Promise<{ year?: string | string[] }> }) {
  const asked = Number((await searchParams).year)
  const found = await asCurrentUser(async (db, user) => (screens(user.role).includes(INDUSTRY) ? { status: await release(db), rows: await progress(db) } : null))
  if (!found?.status)
    return (
      <>
        <h1>{INDUSTRY.name}</h1>
        <p className="empty">이 화면은 사업단 담당자와 대학 관리자만 볼 수 있습니다.</p>
      </>
    )

  const { status, rows } = found
  const years = [...new Set(rows.map((r) => r.ref_year))]
  const year = years.includes(asked) ? asked : years[0]
  const now = rows.filter((r) => r.ref_year === year)
  const all = now.filter((r) => r.segment === '*')
  const goals = all.filter((r) => r.target_state !== 'NONE')
  const others = all.filter((r) => r.target_state === 'NONE' && (SHOWN as string[]).includes(r.metric_code))
  const unknown = goals.filter((r) => !r.achievement_level).length
  const counts = [
    ...Object.entries(LEVELS).map(([level, name]) => ({ name, tone: LEVEL_TONE[level as keyof typeof LEVELS], count: goals.filter((r) => r.achievement_level === level).length })),
    ...(unknown ? [{ name: '달성률 없음', tone: 'mute', count: unknown }] : []),
  ]
  const jobs = (key = '*') => now.find((r) => r.metric_code === 'EMP_RATE' && r.segment === key)
  return (
    <>
      <IndustryNav />
      <PageHead title={INDUSTRY.name} lead="사업 목표에 얼마나 다가갔는지, 미달이 걱정되는 지표가 무엇인지 확인합니다.">
        {year !== undefined && (
          <nav className="years" aria-label="연도">
            {years.map((y) => (
              <Link key={y} href={`/industry?year=${y}`} aria-current={y === year ? 'page' : undefined}>
                {y}년
              </Link>
            ))}
          </nav>
        )}
      </PageHead>
      <ReleaseStatus release={status} version={rows[0]?.formula_version} />
      {year === undefined ? (
        <p className="empty">보여줄 실적이 없습니다. 처음 게시하면 여기에 나타납니다.</p>
      ) : (
        <>
          <section className="section-card" aria-labelledby="goals">
            <h2 id="goals">목표 대비 실적</h2>
            {goals.length ? (
              <>
                <dl className="counts">
                  {counts.map(({ name, tone, count }) => (
                    <div key={name} className={tone}>
                      <dt>{name}</dt>
                      <dd>{count}개</dd>
                    </div>
                  ))}
                </dl>
                <StatusMixBar parts={counts} />
                <ProgressTable name="목표 대비 실적" head="지표" rows={goals} title={nameOf} />
                <p className="help">지표를 누르면 분자와 분모, 값을 만든 실행과 파일을 볼 수 있습니다. 목표는 산학협력 실적 파일의 '사업목표' 시트에서 옵니다.</p>
              </>
            ) : (
              <p className="empty">{status.industryReceivedAt ? '이 연도에는 정한 목표가 없습니다.' : '승인된 산학협력 실적 파일이 없어 목표와 비교할 수 없습니다.'}</p>
            )}
          </section>
          {others.length > 0 && (
            <section aria-labelledby="others">
              <h2 id="others">목표를 정하지 않은 지표</h2>
              <div className="tiles">
                {others.map((r) => (
                  <Tile key={r.metric_code} code={r.metric_code as MetricCode} row={r} href={`/industry/${r.metric_code}?year=${year}`} />
                ))}
              </div>
            </section>
          )}
          {jobs('INTERN') && (
            <section className="section-card" aria-labelledby="interns">
              <h2 id="interns">
                현장실습 참여 여부별 취업률 <span className="scope">{year}년 졸업자</span>
              </h2>
              <Rates head="집단" code="EMP_RATE" departments={SEGMENTS} rowOf={jobs} />
              <p className="help">두 집단의 차이이며 실습의 효과를 뜻하지 않습니다. 취업 의지가 높은 학생이 더 많이 참여했을 수 있습니다.</p>
            </section>
          )}
          <section className="section-card" aria-labelledby="terms">
            <h2 id="terms">표시의 뜻</h2>
            <dl className="terms">
              <dt>달성, 진행, 미달 주의</dt>
              <dd>달성률이 100% 이상, 80% 이상 100% 미만, 80% 미만. 이 서비스가 정한 기준이며 공식 평가 기준이 아님</dd>
              <dt>진행 중, 잠정</dt>
              <dd>학년도나 조사기준일(12월 31일)이 끝나지 않아 실적이 더 바뀔 수 있음. 달성률은 연말 실적을 예측한 값이 아님</dd>
              <dt>사업용 가중 취업률</dt>
              <dd>지역 내 취업을 70%, 지역 외 취업을 30%로 셈하는 지표. 모두 지역 안에 취업해도 최대 70%이며, 위의 취업률과 다른 값</dd>
              <dt>계산 불가</dt>
              <dd>목표값이 없거나 0, 목표를 정한 산식의 버전이 다름, 또는 실적을 계산할 자료가 없음</dd>
              <dt>비공개</dt>
              <dd>인원이 적어 개인을 알아낼 수 있어 숨긴 값</dd>
            </dl>
          </section>
        </>
      )}
    </>
  )
}
