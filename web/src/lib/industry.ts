import type { PoolClient } from 'pg'
import { CURRENT } from './dashboard'
import { amount, difference, type MetricCode, percent, type Row, signed, STATUS } from './metrics'

/** 산학협력 성과 화면이 보여주는 것. 달성률과 증가율은 뷰 metric_progress가 계산한다 (지표 정의서 6장) */
export type Progress = Row & {
  segment: string
  target_state: 'NONE' | 'SET' | 'VERSION_MISMATCH'
  target_value: string | null
  base_year: number | null
  base_value: string | null
  achievement_status: Row['yoy_status']
  achievement_pct: string | null
  achievement_level: 'ACHIEVED' | 'IN_PROGRESS' | 'AT_RISK' | null
  growth_status: Row['yoy_status']
  growth_pct: string | null
  growth_diff: string | null
}

export const LEVELS = { AT_RISK: '미달 주의', IN_PROGRESS: '진행', ACHIEVED: '달성' }
export const LEVEL_TONE = { AT_RISK: 'crit', IN_PROGRESS: 'info', ACHIEVED: 'good' } as const

type Origin = { sources: string[]; formula: string }
const JOBS = ['HAKSA', 'EMPLOYMENT']
const PROGRAMS = ['HAKSA', 'LMS', 'LMS_ENROLL']
const INTERNS = ['HAKSA', 'INDUSTRY']

/** 산학협력 화면에 두는 지표와 순서. 원천은 pipeline/facts.sql이 읽는 표에서 왔다. 여기에 없는 지표도 목표가 있으면 뒤에 보여준다 */
const ORIGINS: Partial<Record<MetricCode, Origin>> = {
  COMPANY_COUNT: { sources: INTERNS, formula: '협약 기간 안에 활동이나 현장실습 시작이 1건 이상 있는 기업. 기업번호로 중복을 제거합니다.' },
  INTERN_STUDENTS: { sources: INTERNS, formula: '현장실습을 1건 이상 시작한 학생. 중복을 제거합니다.' },
  INTERN_COMPLETION_RATE: { sources: INTERNS, formula: '수료한 실습 건수 ÷ 전체 실습 건수' },
  INTERN_STUDENT_RATE: { sources: INTERNS, formula: '실습을 1건 이상 수료한 재학생 ÷ 재학생. 지난 학년도의 재학생 명부는 없어 진행 중인 학년도만 계산합니다.' },
  INTERN_WEIGHTED_RATE: { sources: INTERNS, formula: '학생마다 가장 긴 실습 1건의 가중치(4주 0.5, 8주 1.0, 12주 1.5)의 합 ÷ 대상 학과의 재학생. 모두 12주 이상 실습하면 150%입니다.' },
  WEIGHTED_EMP_RATE: { sources: JOBS, formula: '(지역 내 취업자 × 0.7 + 지역 외 취업자 × 0.3) ÷ 취업대상자. 모두 지역 안에 취업해도 70%이므로 일반 취업률과 비교하지 않습니다.' },
  PROGRAM_PART_RATE: { sources: PROGRAMS, formula: '비교과에 참여한 재학생 ÷ 재학생. 지난 학년도의 재학생 명부는 없어 진행 중인 학년도만 계산합니다.' },
  PROGRAM_COMPLETION_RATE: { sources: PROGRAMS, formula: '비교과 이수 건수 ÷ 참여 건수' },
  LOCAL_EMP_COUNT: { sources: JOBS, formula: '취업자 가운데 직장이 대학과 같은 시·도에 있는 사람' },
  LOCAL_SETTLE_RATE: { sources: JOBS, formula: '지역 내 취업자 ÷ 취업자' },
  LOCAL_EMP_RATE: { sources: JOBS, formula: '지역 내 취업자 ÷ 취업대상자' },
  OUTSIDE_EMP_RATE: { sources: JOBS, formula: '지역 외 취업자 ÷ 취업대상자' },
}
const MORE: Partial<Record<MetricCode, Origin>> = {
  EMP_RATE: { sources: JOBS, formula: '취업자 ÷ 취업대상자' },
  EMP_INFO_RATE: { sources: JOBS, formula: '취업 상태를 확인한 졸업자 ÷ 졸업자' },
  LMS_COMPLETION_RATE: { sources: ['HAKSA', 'LMS_ENROLL'], formula: '이수한 수강 건수 ÷ 전체 수강 건수' },
}
export const SHOWN = Object.keys(ORIGINS) as MetricCode[]
export const ALL = [...SHOWN, ...Object.keys(MORE)] as MetricCode[]
export const origin = (code: MetricCode) => ORIGINS[code] ?? MORE[code]

/** 졸업연도의 지표와 학년도의 지표는 같은 숫자의 해라도 기간이 다르다 (지표 정의서 2장) */
export const period = (code: MetricCode, year: number) => (origin(code)?.sources === JOBS ? `${year}년 졸업자` : `${year}학년도`)

/** 대학 전체의 값. 현장실습 참여 여부로 나눈 취업률도 함께 준다 */
export async function progress(db: PoolClient): Promise<Progress[]> {
  const { rows } = await db.query(
    `select metric_code, formula_version, ref_year, department_key, department_name, segment, status, numerator, denominator, value, period_state, yoy_status, yoy_diff,
       target_state, target_value, base_year, base_value, achievement_status, achievement_pct, achievement_level, growth_status, growth_pct, growth_diff
     ${CURRENT} and department_key = '*' and ref_year > 0 and metric_code = any ($1) order by ref_year desc, array_position($1, metric_code)`,
    [ALL],
  )
  return rows
}

/** 달성률 칸에 적을 글자. 목표가 없는 지표에는 칸을 두지 않으므로 null */
export function achievement(row: Progress): string | null {
  if (row.achievement_status === 'NOT_APPLICABLE') return null
  return row.achievement_status === 'OK' ? percent(row.achievement_pct) : STATUS[row.achievement_status]
}

export function target(code: MetricCode, row: Progress): string {
  return row.target_value === null ? '–' : amount(code, row.target_value)
}

/** 목표까지 남은 양. 넘었으면 넘은 양 */
export function remaining(code: MetricCode, row: Progress): string | null {
  if (row.achievement_status !== 'OK') return null
  const gap = Number(row.value) - Number(row.target_value)
  const text = difference(code, String(Math.abs(gap))).replace('+', '')
  return gap >= 0 ? `${text} 초과` : `${text} 부족`
}

/** 기준연도 대비 증가율. 비율은 오해하기 쉬워 차이를 함께 적는다 */
export function growth(code: MetricCode, row: Progress): string | null {
  if (row.growth_status === 'NOT_APPLICABLE') return null
  if (row.growth_status !== 'OK') return STATUS[row.growth_status]
  return `${signed(row.growth_pct)}${percent(String(Math.abs(Number(row.growth_pct))))} (${difference(code, row.growth_diff)})`
}

/** 달성률을 계산하지 못한 이유 */
export function reason(row: Progress): string | null {
  if (row.achievement_status === 'SUPPRESSED') return '인원이 적어 실적을 숨겼으므로 달성률도 숨깁니다.'
  if (row.achievement_status !== 'NOT_COMPUTABLE') return null
  if (row.status === 'NOT_COMPUTABLE') return '실적을 계산할 수 없어 달성률도 없습니다.'
  if (row.target_state === 'VERSION_MISMATCH') return `목표를 정한 산식의 버전이 실적의 산식 버전 ${row.formula_version}과 달라 비교하지 않습니다.`
  return row.target_value === null ? '목표값이 비어 있습니다.' : '목표값이 0이라 나눌 수 없습니다.'
}

export const known = (code: string): code is MetricCode => (ALL as string[]).includes(code)

export type Origins = { run_id: string; source_code: string; day: string; ended_at: Date | null; read_count: number | null; valid_count: number | null; quarantined_count: number | null }[]

export type Check = { run_id: string; day: string; status: string; error_code: string | null; read_count: number | null; valid_count: number | null; quarantined_count: number | null }

/** 산학협력 파일의 최근 검사 */
export async function checks(db: PoolClient): Promise<Check[]> {
  const { rows } = await db.query(
    `select run_id, as_of_date as day, status, error_code, read_count, valid_count, quarantined_count
     from svc.pipeline_run where university_id = svc.ctx_university() and source_code = 'INDUSTRY' order by started_at desc, run_id desc limit 5`,
  )
  return rows
}

/** 지금 보이는 게시에 쓴 실행 가운데 이 원천들의 것 */
export async function origins(db: PoolClient, sources: string[]): Promise<Origins> {
  const { rows } = await db.query(
    `select r.run_id, r.source_code, r.as_of_date as day, r.ended_at, r.read_count, r.valid_count, r.quarantined_count
     from svc.published_university p join svc.release l using (release_id, university_id) join svc.pipeline_run r on r.university_id = p.university_id and r.run_id = any (l.run_ids)
     where p.university_id = svc.ctx_university() and r.source_code = any ($1) order by array_position($1, r.source_code)`,
    [sources],
  )
  return rows
}
