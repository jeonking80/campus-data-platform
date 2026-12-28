/** 지표의 이름과 단위 (지표 정의서 1장). 계산은 하지 않는다 */
type Metric = { name: string; unit: '%' | '개' | '명'; parts?: [string, string]; max?: string }

export const METRICS = {
  EMP_RATE: { name: '취업률', unit: '%', parts: ['취업자', '취업대상자'] },
  EMP_INFO_RATE: { name: '취업 정보 확보율', unit: '%', parts: ['상태 확인', '졸업자'] },
  LOCAL_SETTLE_RATE: { name: '지역 정주율', unit: '%', parts: ['지역 내 취업자', '취업자'] },
  LOCAL_EMP_COUNT: { name: '지역 내 취업자', unit: '명' },
  LOCAL_EMP_RATE: { name: '지역 내 취업률', unit: '%', parts: ['지역 내 취업자', '취업대상자'] },
  OUTSIDE_EMP_RATE: { name: '지역 외 취업률', unit: '%', parts: ['지역 외 취업자', '취업대상자'] },
  WEIGHTED_EMP_RATE: { name: '사업용 가중 취업률', unit: '%', parts: ['가중치를 곱한 취업자', '취업대상자'], max: '최대 70%' },
  LMS_COMPLETION_RATE: { name: '교육 이수율', unit: '%', parts: ['이수', '수강 등록'] },
  PROGRAM_PART_RATE: { name: '비교과 참여율', unit: '%', parts: ['참여 학생', '재학생'] },
  PROGRAM_COMPLETION_RATE: { name: '비교과 이수율', unit: '%', parts: ['이수', '참여'] },
  COMPANY_COUNT: { name: '참여 기업', unit: '개' },
  INTERN_STUDENTS: { name: '현장실습 참여 학생', unit: '명' },
  INTERN_COMPLETION_RATE: { name: '현장실습 수료율', unit: '%', parts: ['수료한 실습', '전체 실습'] },
  INTERN_STUDENT_RATE: { name: '현장실습 이수학생 비율', unit: '%', parts: ['수료한 재학생', '재학생'] },
  INTERN_WEIGHTED_RATE: { name: '사업용 가중 이수학생 비율', unit: '%', parts: ['가중치의 합', '대상 학과 재학생'], max: '최대 150%' },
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

export const STATUS = { SUPPRESSED: '비공개', NOT_COMPUTABLE: '계산 불가' }
const whole = new Intl.NumberFormat('ko-KR', { maximumFractionDigits: 1 })
const rate = new Intl.NumberFormat('ko-KR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })

export type Shown = { kind: 'OK' | 'SUPPRESSED' | 'NOT_COMPUTABLE' | 'NO_DATA'; text: string }

/** 화면에 적을 값. 숨긴 값, 계산할 수 없는 값, 행이 없는 것, 0을 서로 다르게 적는다 */
export function show(code: MetricCode, row: Row | undefined): Shown {
  if (!row) return { kind: 'NO_DATA', text: '데이터 없음' }
  if (row.status !== 'OK') return { kind: row.status, text: STATUS[row.status] }
  return { kind: 'OK', text: amount(code, row.value) }
}

/** 단위를 붙인 숫자. 비율은 소수 첫째 자리까지 */
export function amount(code: MetricCode, value: string | null): string {
  const { unit } = METRICS[code]
  return unit === '%' ? `${rate.format(Number(value))}%` : `${whole.format(Number(value))}${unit}`
}

/** 부호를 붙인 차이. 비율은 %p, 건수는 단위 그대로 */
export function difference(code: MetricCode, value: string | null): string {
  const { unit } = METRICS[code]
  return signed(value) + (unit === '%' ? `${rate.format(Math.abs(Number(value)))}%p` : `${whole.format(Math.abs(Number(value)))}${unit}`)
}

export const percent = (value: string | null) => `${rate.format(Number(value))}%`
export const signed = (value: string | null) => (Number(value) > 0 ? '+' : Number(value) < 0 ? '−' : '')

/** 비율의 분자와 분모. '취업자 480 / 취업대상자 720' */
export function parts(code: MetricCode, row: Row | undefined): string | null {
  const names = (METRICS[code] as Metric).parts
  if (!names || row?.status !== 'OK') return null
  return `${names[0]} ${whole.format(Number(row.numerator))} / ${names[1]} ${whole.format(Number(row.denominator))}`
}

/** 전년 비교 */
export function change(code: MetricCode, row: Row | undefined): string | null {
  if (row?.status !== 'OK' || row.yoy_status === 'NOT_APPLICABLE') return null
  if (row.yoy_status !== 'OK') return `전년 비교 ${STATUS[row.yoy_status]}`
  return Number(row.yoy_diff) === 0 ? '전년과 같음' : `전년보다 ${difference(code, row.yoy_diff)}`
}

/** 한 게시의 지표에서 연도, 학과, 지표로 값을 찾는다. 브라우저의 화면도 함께 쓴다 */
export class Metrics {
  constructor(readonly rows: Row[]) {}

  get version(): number | undefined {
    return this.rows[0]?.formula_version
  }

  /** 최근 연도부터 */
  get years(): number[] {
    return [...new Set(this.rows.map((r) => r.ref_year))].filter((y) => y > 0).sort((a, b) => b - a)
  }

  /** 큰 숫자로 보여줄 범위. 대학 전체를 볼 수 없는 교수는 소속 학과 */
  get scope(): { key: string; name: string | null } {
    const row = this.rows.find((r) => r.department_key === '*') ?? this.rows[0]
    return { key: row?.department_key ?? '*', name: row?.department_name ?? null }
  }

  row(code: MetricCode, year: number, department = this.scope.key): Row | undefined {
    return this.rows.find((r) => r.metric_code === code && r.ref_year === year && r.department_key === department)
  }

  /** 이 지표들 가운데 하나라도 행이 있는 학과. 행이 없는 연도에는 비어 있다 */
  departments(codes: MetricCode[], year: number): { key: string; name: string }[] {
    const found = new Map<string, string>()
    for (const r of this.rows)
      if (r.ref_year === year && r.department_key !== '*' && (codes as string[]).includes(r.metric_code)) found.set(r.department_key, r.department_name ?? r.department_key)
    return [...found].map(([key, name]) => ({ key, name }))
  }
}

/** 전년과 견줄 글자. 끝나지 않은 기간을 지난 기간 전체와 빼면 떨어진 것처럼 보이므로, 그때는 차이 대신 지난 값을 그대로 적는다 */
export function versus(code: MetricCode, row: Row | undefined, before: Row | undefined): { text: string; trend: '' | 'up' | 'down' } | null {
  if (row?.status !== 'OK') return null
  if (row.period_state === 'PROVISIONAL' || row.period_state === 'IN_PROGRESS') {
    const whole = row.period_state === 'IN_PROGRESS' && before?.status === 'OK' ? ' 전체' : ''
    return { text: `${row.ref_year - 1}년${whole} ${show(code, before).text}`, trend: '' }
  }
  const text = change(code, row)
  const diff = row.yoy_status === 'OK' ? Number(row.yoy_diff) : 0
  return text === null ? null : { text, trend: diff > 0 ? 'up' : diff < 0 ? 'down' : '' }
}
