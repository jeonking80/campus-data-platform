import type { PoolClient } from 'pg'
import type { Tone } from '@/components/badge'

/** 데이터 운영 화면이 보여주는 것. 무엇이 보이는지는 RLS가 정한다: 데이터 운영자는 모든 대학, 대학 관리자는 소속 대학 */

export const STATUS: Record<string, string> = { RUNNING: '실행 중', FAILED: '실패', BLOCKED: '중단', ACCEPTED: '승인' }
export const STATUS_TONE: Record<string, Tone> = { RUNNING: 'info', FAILED: 'crit', BLOCKED: 'warn', ACCEPTED: 'good' }

/** 실행이 실패한 이유. 서비스 DB에는 코드만 있고 자세한 내용은 운영 DB에 있다 */
export const FAILURES: Record<string, string> = {
  SOURCE_UNAVAILABLE: '원천에 접속하지 못함',
  FILE_REJECTED: '파일이 없거나 잘못됨',
  INTERRUPTED: '도중에 끊김',
  MISMATCH: '건수 대조가 맞지 않음',
  ERROR: '처리 오류',
}

export const REASONS: Record<string, string> = {
  REQUIRED_MISSING: '필수값 없음',
  TYPE_INVALID: '형식이 틀림',
  RANGE_INVALID: '범위를 벗어남',
  CODE_UNMAPPED: '모르는 코드',
  DUPLICATE_EXACT: '똑같은 중복',
  DUPLICATE_CONFLICT: '값이 다른 중복',
  STUDENT_NOT_FOUND: '없는 학번',
  COMPANY_NOT_FOUND: '없는 기업',
  REFERENCE_NOT_FOUND: '없는 참조',
  PARENT_QUARANTINED: '연결할 행이 격리됨',
  PERIOD_INVALID: '기간이 틀림',
  YEAR_MISMATCH: '연도가 다름',
  FOREIGN_CONFLICT: '내·외국인 구분이 다름',
}

/** 사유마다 원천에서 고칠 것 */
export const FIXES: Record<string, string> = {
  REQUIRED_MISSING: '비어 있는 칸을 채웁니다.',
  TYPE_INVALID: '숫자나 날짜의 형식을 맞춥니다.',
  RANGE_INVALID: '허용한 범위의 값인지 확인합니다.',
  CODE_UNMAPPED: '코드표에 있는 코드로 바꾸거나 새 코드를 등록합니다.',
  DUPLICATE_EXACT: '같은 내용이 두 번 들어왔습니다. 한 줄은 집계에 쓰므로 나머지를 지웁니다.',
  DUPLICATE_CONFLICT: '같은 번호에 값이 다릅니다. 맞는 줄만 남깁니다.',
  STUDENT_NOT_FOUND: '학사 시스템에 없는 학번입니다. 학번을 확인합니다.',
  COMPANY_NOT_FOUND: "'기업' 시트에 없는 기업번호입니다. 기업을 추가하거나 번호를 고칩니다.",
  REFERENCE_NOT_FOUND: '가리키는 과정이나 프로그램이 있는지 확인합니다.',
  PARENT_QUARANTINED: '연결된 행의 오류를 고치면 함께 풀립니다.',
  PERIOD_INVALID: '시작일과 종료일의 순서를 확인합니다.',
  YEAR_MISMATCH: '날짜와 연도가 맞는지 확인합니다.',
  FOREIGN_CONFLICT: '학사 시스템의 내·외국인 구분과 맞춥니다.',
}

export const TABLES: Record<string, string> = {
  DEPT: '학과',
  PROFESSOR: '교수',
  STUDENT: '학생',
  ADVISOR: '지도교수 배정',
  COURSE: '교과목',
  GRADE: '성적',
  LMS_COURSE: 'LMS 과정',
  PROGRAM: '비교과 프로그램',
  LMS_ENROLLMENT: 'LMS 이수',
  PROGRAM_PARTICIPATION: '비교과 참여',
  EMPLOYMENT: '취업 등록',
  COMPANY: '기업',
  COMPANY_ACTIVITY: '기업 활동',
  INTERNSHIP: '현장실습',
  KPI_TARGET: '사업 목표',
}

export type Counts = { read_count: number | null; valid_count: number | null; quarantined_count: number | null; reread_count: number | null }

/** 입력 = 적재 + 격리 + 다시 읽은 중복. 검증까지 가지 못해 건수가 없으면 null */
export function balanced(c: Counts): boolean | null {
  if (c.read_count === null || c.valid_count === null || c.quarantined_count === null || c.reread_count === null) return null
  return c.read_count === c.valid_count + c.quarantined_count + c.reread_count
}

export type Run = Counts & {
  run_id: string
  university: string
  source_code: string
  status: string
  started_at: Date
  seconds: number | null
  error_code: string | null
  /** 지금 화면에 보이는 게시에 쓴 실행 */
  published: boolean
  /** 그날 같은 원천의 마지막 실행 */
  latest: boolean
  /** 전에 읽었고 아직 해결되지 않은 격리. 격리 목록을 올리지 않은 실행이면 null */
  carried: number | null
}

export type YearCount = Counts & { run_id: string; survey_year: number | null }
export type Reason = { university: string; source_table: string; column_name: string | null; reason_code: string; is_derived: boolean; count: number }
export type Item = Omit<Reason, 'count'> & { raw_run_id: string; row_no: number; source_record_id: string | null }
export type Publication = { university: string; as_of: string | null; published_at: Date | null; attempt: string | null; status: string | null; attempted_at: Date | null; failed: string[] | null }

export const ITEMS = 100
export const DAYS = 14

/** 대학마다 화면에 보이는 게시와 마지막 시도 */
export async function publications(db: PoolClient): Promise<Publication[]> {
  const { rows } = await db.query(
    `select u.name as university, r.as_of_date as as_of, r.published_at, p.last_attempt_as_of as attempt, p.last_attempt_status as status, p.last_attempt_at as attempted_at, p.last_failed_sources as failed
     from svc.university u left join svc.published_university p using (university_id) left join svc.release r on r.release_id = p.release_id order by u.university_id`,
  )
  return rows
}

/** 실행이 있는 최근 기준일. 최근 날부터 */
export async function days(db: PoolClient): Promise<string[]> {
  const { rows } = await db.query('select distinct as_of_date as day from svc.pipeline_run order by 1 desc limit $1', [DAYS])
  return rows.map((r) => r.day)
}

const RUNS = `
  with run as (
    select r.*, u.name as university,
      r.run_id = any (l.run_ids) as published,
      row_number() over (partition by r.university_id, r.source_code order by r.started_at desc, r.run_id desc) = 1 as latest
    from svc.pipeline_run r join svc.university u using (university_id)
      left join svc.published_university p using (university_id) left join svc.release l on l.release_id = p.release_id
    where r.as_of_date = $1)`

export async function runs(db: PoolClient, day: string): Promise<Run[]> {
  const { rows } = await db.query(
    `${RUNS}
     select run_id, university, source_code, status, read_count, valid_count, quarantined_count, reread_count, started_at, error_code, coalesce(published, false) as published, latest,
       extract(epoch from ended_at - started_at)::float8 as seconds,
       case when quarantine_listed then (select count(*)::int from svc.quarantine_item q where q.run_id = run.run_id) - quarantined_count end as carried
     from run order by university_id, array_position(array['HAKSA','HAKSA_GRADE','LMS','LMS_ENROLL','EMPLOYMENT','INDUSTRY'], source_code), started_at desc, run_id desc`,
    [day],
  )
  return rows
}

/** 취업 등록의 조사연도별 건수. 이 기록이 생기기 전의 실행에는 없다 */
export async function yearCounts(db: PoolClient, day: string): Promise<YearCount[]> {
  const { rows } = await db.query(
    `select y.* from svc.pipeline_year_count y join svc.pipeline_run using (run_id) where as_of_date = $1 order by survey_year desc nulls last`,
    [day],
  )
  return rows
}

// 원천마다 그날 마지막으로 검증한 실행의 격리 목록
const QUARANTINE = `${RUNS}, checked as (select distinct on (university_id, source_code) * from run where read_count is not null order by university_id, source_code, started_at desc, run_id desc)`

export async function reasons(db: PoolClient, day: string): Promise<Reason[]> {
  const { rows } = await db.query(
    `${QUARANTINE}
     select university, source_table, column_name, reason_code, is_derived, count(*)::int as count
     from svc.quarantine_item join checked using (run_id) group by checked.university_id, 1, 2, 3, 4, 5 order by checked.university_id, is_derived, count desc, 2, 3, 4`,
    [day],
  )
  return rows
}

export async function items(db: PoolClient, day: string): Promise<Item[]> {
  const { rows } = await db.query(
    `${QUARANTINE}
     select university, source_table, column_name, reason_code, is_derived, raw_run_id, row_no, source_record_id
     from svc.quarantine_item join checked using (run_id) order by is_derived, checked.university_id, source_table, raw_run_id, row_no limit $2`,
    [day, ITEMS],
  )
  return rows
}
