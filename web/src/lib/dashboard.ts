import type { PoolClient } from 'pg'
import type { MetricCode, Row } from './metrics'

export const SOURCES: Record<string, string> = {
  HAKSA: '학사',
  HAKSA_GRADE: '성적',
  LMS: 'LMS',
  LMS_ENROLL: 'LMS 이수·비교과',
  EMPLOYMENT: '취업 등록',
  INDUSTRY: '산학협력 실적',
  PUBLISH: '게시',
}

export type Release = {
  university: string
  /** 화면에 보이는 게시. 게시된 적이 없으면 null */
  asOf: string | null
  publishedAt: Date | null
  industryReceivedAt: Date | null
  /** 마지막 시도가 실패했을 때만 있다 */
  failure: { asOf: string; sources: string[] } | null
}

/** 대학 이름과 게시 상태. 소속 대학이 없는 사용자에게는 null */
export async function release(db: PoolClient): Promise<Release | null> {
  const { rows } = await db.query(
    `select u.name, r.as_of_date, r.published_at, r.industry_received_at, p.last_attempt_as_of, p.last_attempt_status, p.last_failed_sources
     from svc.university u left join svc.published_university p using (university_id) left join svc.release r on r.release_id = p.release_id
     where u.university_id = svc.ctx_university()`,
  )
  const row = rows[0]
  if (!row) return null
  return {
    university: row.name,
    asOf: row.as_of_date,
    publishedAt: row.published_at,
    industryReceivedAt: row.industry_received_at,
    failure: row.last_attempt_status === 'FAILED' ? { asOf: row.last_attempt_as_of, sources: row.last_failed_sources } : null,
  }
}

/** 지금 보이는 게시의 지표만. 산식 버전이 여럿이면 가장 새 버전만 */
export const CURRENT = `from svc.metric_progress m join svc.published_university p using (release_id, university_id)
     where formula_version = (select max(formula_version) from svc.metric_value where release_id = p.release_id)`

/** 대시보드의 지표. 참여 여부로 나눈 값은 산학협력 화면에서 쓴다 */
export async function metrics(db: PoolClient): Promise<Metrics> {
  const { rows } = await db.query<Row>(
    `select metric_code, formula_version, ref_year, department_key, department_name, status, numerator, denominator, value, period_state, yoy_status, yoy_diff
     ${CURRENT} and segment = '*' order by department_key`,
  )
  return new Metrics(rows)
}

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
