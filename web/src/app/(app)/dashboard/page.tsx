import { ChevronRight } from 'lucide-react'
import type { Metadata } from 'next'
import Link from 'next/link'
import { redirect } from 'next/navigation'
import { type Tone } from '@/components/badge'
import { Explorer, type Group } from '@/components/explorer'
import { MetricTable } from '@/components/metric'
import { PageHead } from '@/components/page-head'
import { TabCard } from '@/components/ui/tabs'
import { summary } from '@/lib/companies'
import { asCurrentUser } from '@/lib/current'
import { metrics, release } from '@/lib/dashboard'
import { progress } from '@/lib/industry'
import { METRICS, type MetricCode, PERIOD, show } from '@/lib/metrics'
import { reasons } from '@/lib/operations'
import { COMPANIES, DASHBOARD, INDUSTRY, OPERATIONS, screens, STUDENTS } from '@/lib/roles'

export const metadata: Metadata = { title: '통합 대시보드' }

const EMPLOYMENT: MetricCode[] = ['EMP_RATE', 'EMP_INFO_RATE', 'LOCAL_SETTLE_RATE']
const EDUCATION: MetricCode[] = ['LMS_COMPLETION_RATE', 'PROGRAM_PART_RATE', 'PROGRAM_COMPLETION_RATE']
const COOPERATION: MetricCode[] = ['COMPANY_COUNT', 'INTERN_STUDENTS']
const QUALITY: MetricCode[] = ['UNREGISTERED_COUNT', 'QUARANTINED_COUNT', 'SIDO_UNKNOWN_COUNT']

const TERMS = [
  ['비공개', '인원이 적어 개인을 알아낼 수 있거나, 다른 숫자에서 거꾸로 계산할 수 있어 숨긴 값'],
  ['계산 불가', '분모가 0이거나, 지난 학년도의 재학생 명부처럼 계산에 필요한 자료가 없는 값'],
  ['데이터 없음', '그 연도에 셀 자료가 없음. 0과 다름'],
  ['잠정, 진행 중', '조사기준일(12월 31일)이나 학년도가 끝나지 않아 값이 더 바뀔 수 있음. 지난해와의 차이를 계산하지 않고 지난해 값을 그대로 보여줌'],
] as const

type Todo = { tone: Tone; name: string; count: string; detail: string; href?: string }

export default async function Dashboard({ searchParams }: { searchParams: Promise<{ year?: string | string[] }> }) {
  const asked = Number((await searchParams).year)
  const found = await asCurrentUser(async (db, user) => {
    const own = screens(user.role)
    if (own[0] !== DASHBOARD) return { first: own[0] }
    const status = await release(db)
    const [industry, operations] = [own.includes(INDUSTRY), own.includes(OPERATIONS)]
    const day = status?.asOf
    return {
      first: DASHBOARD,
      own,
      status,
      data: await metrics(db),
      goals: industry ? (await progress(db)).filter((r) => r.segment === '*' && r.achievement_level === 'AT_RISK') : null,
      agreements: industry && day ? await summary(db, day) : null,
      quarantined: operations && day ? (await reasons(db, day)).reduce((n, r) => n + r.count, 0) : null,
    }
  })
  if (found.first && found.first !== DASHBOARD) redirect(found.first.href)
  const { own, status, data } = found
  if (!status || !data)
    return (
      <>
        <h1>{DASHBOARD.name}</h1>
        <p className="empty">볼 수 있는 화면이 없습니다.</p>
      </>
    )

  const year = data.years.includes(asked) ? asked : data.years[0]
  const department = data.scope.name // 교수에게만 있다. 대학 단위로만 계산하는 지표는 '데이터 없음'이 아니라 아예 보여주지 않는다
  const has = (codes: MetricCode[]) => codes.filter((c) => !department || data.rows.some((r) => r.metric_code === c))
  const groups: Group[] = [
    { id: 'employment', name: '취업', scope: `${year}년 졸업자`, codes: has(EMPLOYMENT) },
    { id: 'education', name: '교육', scope: `${year}학년도`, codes: has(EDUCATION) },
    { id: 'industry', name: '산학협력', scope: `${year}학년도`, codes: has(COOPERATION) },
  ].filter((g) => g.codes.length)

  // 지금 손볼 것. 그 일을 맡은 역할에게만 보인다
  const risky = found.goals?.filter((r) => r.ref_year === year) ?? []
  const soon = found.agreements?.SOON ?? 0
  const missing = department || found.goals || year === undefined ? undefined : data.row('UNREGISTERED_COUNT', year)
  const todo: Todo[] = [
    ...(risky.length ? [{ tone: 'crit' as const, name: '목표 미달 주의', count: `${risky.length}건`, detail: risky.map((r) => METRICS[r.metric_code as MetricCode].name).join(', '), href: `${INDUSTRY.href}?year=${year}` }] : []),
    ...(soon ? [{ tone: 'warn' as const, name: '협약 만료 임박', count: `${soon}곳`, detail: '60일 안에 끝남', href: `${COMPANIES.href}?state=SOON` }] : []),
    ...(found.quarantined ? [{ tone: 'warn' as const, name: '확인할 데이터', count: `${found.quarantined.toLocaleString('ko-KR')}행`, detail: '오류가 있어 집계에서 뺀 행', href: OPERATIONS.href }] : []),
    ...(missing?.status === 'OK' && Number(missing.value) ? [{ tone: 'warn' as const, name: '취업 상태 미등록', count: show('UNREGISTERED_COUNT', missing).text, detail: `${year}년 졸업자` }] : []),
  ]
  const split = [...EMPLOYMENT, ...EDUCATION].filter((c) => year !== undefined && data.departments([c], year).length) // 학과로 나누어 계산하는 지표만
  const years = (codes: MetricCode[], of: MetricCode) => data.years.map((y) => ({ key: String(y), name: `${y}년`, note: PERIOD[data.row(of, y)?.period_state ?? 'FINAL'], rowOf: (c: MetricCode) => data.row(c, y) }))
  return (
    <>
      <PageHead title={<>통합 대시보드{department && <span className="scope"> {department}</span>}</>} release={status} version={data.version} terms={TERMS}>
        {year !== undefined && (
          <nav className="years" aria-label="연도">
            {data.years.map((y) => (
              <Link key={y} href={`/dashboard?year=${y}`} scroll={false} aria-current={y === year ? 'page' : undefined}>
                {y}년
              </Link>
            ))}
          </nav>
        )}
      </PageHead>
      {todo.length > 0 && (
        <ul className="todo flex flex-wrap gap-2.5" aria-label="확인할 일">
          {todo.map(({ tone, name, count, detail, href }) => {
            const inside = (
              <>
                <span className="size-2 flex-none rounded-full bg-tone-mark" aria-hidden="true" />
                <span className="flex-none font-semibold">
                  {name} <strong className="text-tone">{count}</strong>
                </span>
                <span className="min-w-0 truncate text-[13px] text-muted">{detail}</span>
                {href && <ChevronRight className="ml-auto flex-none text-muted" size={16} aria-hidden="true" />}
              </>
            )
            const look = `${tone} flex h-10 items-center gap-2 rounded-[10px] border border-tone-line bg-surface px-3.5 text-ink`
            return (
              <li key={name} className="min-w-0 flex-[1_1_280px]">
                {href ? (
                  <Link className={`${look} transition-colors hover:bg-tone-soft`} href={href} prefetch={false}>
                    {inside}
                  </Link>
                ) : (
                  <p className={look}>{inside}</p>
                )}
              </li>
            )
          })}
        </ul>
      )}
      {year === undefined ? (
        <p className="empty">보여줄 지표가 없습니다. 처음 게시하면 여기에 나타납니다.</p>
      ) : (
        <>
          <Explorer rows={data.rows} year={year} groups={groups} students={!department && !!own?.includes(STUDENTS)} basis={!!own?.includes(INDUSTRY)} />
          {!department && (
            <TabCard
              label="상세 표"
              tabs={[
                ...(!split.length
                  ? []
                  : [
                      {
                        id: 'departments',
                        name: `학과별 (${year}년)`,
                        content: <MetricTable head="학과" codes={split} lines={data.departments(split, year).map((d) => ({ ...d, rowOf: (c) => data.row(c, year, d.key) }))} />,
                      },
                    ]),
                { id: 'years', name: '졸업연도별 취업', content: <MetricTable head="졸업연도" codes={EMPLOYMENT} lines={years(EMPLOYMENT, 'EMP_RATE')} /> },
                {
                  id: 'quality',
                  name: '확인이 필요한 인원',
                  content: (
                    <>
                      <MetricTable head="졸업연도" codes={QUALITY} lines={years(QUALITY, 'UNREGISTERED_COUNT')} />
                      <p className="mt-3 text-[13px] text-muted">
                        학적 오류로 집계에서 빠진 졸업자 <strong className="text-ink">{show('GRAD_QUARANTINED_COUNT', data.row('GRAD_QUARANTINED_COUNT', 0)).text}</strong> <span className="tag">모든 연도</span>
                      </p>
                    </>
                  ),
                },
              ]}
            />
          )}
        </>
      )}
    </>
  )
}
