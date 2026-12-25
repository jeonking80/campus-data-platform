/** 지표의 이름과 단위 (지표 정의서 1장). 계산은 하지 않는다 */
type Metric = { name: string; unit: '%' | '개' | '명'; parts?: [string, string] }

export const METRICS = {
  EMP_RATE: { name: '취업률', unit: '%', parts: ['취업자', '취업대상자'] },
  EMP_INFO_RATE: { name: '취업 정보 확보율', unit: '%', parts: ['상태 확인', '졸업자'] },
  LOCAL_SETTLE_RATE: { name: '지역 정주율', unit: '%', parts: ['지역 내 취업자', '취업자'] },
  LMS_COMPLETION_RATE: { name: '교육 이수율', unit: '%', parts: ['이수', '수강 등록'] },
  PROGRAM_PART_RATE: { name: '비교과 참여율', unit: '%', parts: ['참여 학생', '재학생'] },
  PROGRAM_COMPLETION_RATE: { name: '비교과 이수율', unit: '%', parts: ['이수', '참여'] },
  COMPANY_COUNT: { name: '참여 기업', unit: '개' },
  INTERN_STUDENTS: { name: '현장실습 참여 학생', unit: '명' },
  GRAD_QUARANTINED_COUNT: { name: '졸업자 격리', unit: '명' },
  UNREGISTERED_COUNT: { name: '미상(미등록)', unit: '명' },
  QUARANTINED_COUNT: { name: '미상(격리)', unit: '명' },
  SIDO_UNKNOWN_COUNT: { name: '소재지 미상', unit: '명' },
} satisfies Record<string, Metric>

export type MetricCode = keyof typeof METRICS

type Status = 'OK' | 'SUPPRESSED' | 'NOT_COMPUTABLE'

/** svc.metric_progress의 한 행. 숫자는 DB가 준 문자열 그대로 둔다 */
export type Row = {
  metric_code: string
  formula_version: number
  ref_year: number
  department_key: string
  department_name: string | null
  status: Status
  numerator: string | null
  denominator: string | null
  value: string | null
  period_state: 'PROVISIONAL' | 'IN_PROGRESS' | 'FINAL' | null
  yoy_status: Status | 'NOT_APPLICABLE'
  yoy_diff: string | null
}

export const PERIOD = { PROVISIONAL: '잠정', IN_PROGRESS: '진행 중', FINAL: null }
export const PERIOD_HELP = {
  PROVISIONAL: '조사기준일(12월 31일) 전이라 값이 더 바뀔 수 있습니다.',
  IN_PROGRESS: '학년도가 끝나지 않아 지난 학년도 전체와 바로 비교하기 어렵습니다.',
  FINAL: null,
}

const STATUS = { SUPPRESSED: '비공개', NOT_COMPUTABLE: '계산 불가' }
const whole = new Intl.NumberFormat('ko-KR', { maximumFractionDigits: 1 })
const rate = new Intl.NumberFormat('ko-KR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })

export type Shown = { kind: 'OK' | 'SUPPRESSED' | 'NOT_COMPUTABLE' | 'NO_DATA'; text: string }

/** 화면에 적을 값. 숨긴 값, 계산할 수 없는 값, 행이 없는 것, 0을 서로 다르게 적는다 */
export function show(code: MetricCode, row: Row | undefined): Shown {
  if (!row) return { kind: 'NO_DATA', text: '데이터 없음' }
  if (row.status !== 'OK') return { kind: row.status, text: STATUS[row.status] }
  const { unit } = METRICS[code]
  return { kind: 'OK', text: unit === '%' ? `${rate.format(Number(row.value))}%` : `${whole.format(Number(row.value))}${unit}` }
}

/** 비율의 분자와 분모. '취업자 480 / 취업대상자 720' */
export function parts(code: MetricCode, row: Row | undefined): string | null {
  const names = (METRICS[code] as Metric).parts
  if (!names || row?.status !== 'OK') return null
  return `${names[0]} ${whole.format(Number(row.numerator))} / ${names[1]} ${whole.format(Number(row.denominator))}`
}

/** 전년 비교. 비율은 %p, 건수는 단위 그대로 */
export function change(code: MetricCode, row: Row | undefined): string | null {
  if (row?.status !== 'OK' || row.yoy_status === 'NOT_APPLICABLE') return null
  if (row.yoy_status !== 'OK') return `전년 비교 ${STATUS[row.yoy_status]}`
  const { unit } = METRICS[code]
  const diff = Number(row.yoy_diff)
  if (diff === 0) return '전년과 같음'
  return `전년보다 ${diff > 0 ? '+' : '−'}${unit === '%' ? `${rate.format(Math.abs(diff))}%p` : `${whole.format(Math.abs(diff))}${unit}`}`
}
