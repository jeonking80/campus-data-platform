import type { PoolClient } from 'pg'
import type { Tone } from '@/components/badge'
import type { Role } from './roles'
import { orderBy } from './sort'

/** 학생 화면이 보여주는 것. 어느 학생이 보이는지는 RLS가 정한다 (데이터 설계서 10장).
 * 글자로 늘어놓을 때는 collate "C"를 쓴다. DB의 기본 정렬은 설치마다 다르고 한글이 가나다순이 아닌 곳도 있다 */

export const PAGE = 50

export const STATUS: Record<string, string> = { ENROLLED: '재학', ON_LEAVE: '휴학', COMPLETED: '수료', GRADUATED: '졸업', WITHDRAWN: '제적·자퇴' }
export const STATUS_TONE: Record<string, Tone> = { ENROLLED: 'info', ON_LEAVE: 'warn', COMPLETED: 'mute', GRADUATED: 'good', WITHDRAWN: 'mute' }
export const PROGRESS: Record<string, string> = { IN_PROGRESS: '진행 중', COMPLETED: '이수', DROPPED: '중도 포기' }
export const PROGRESS_TONE: Record<string, Tone> = { IN_PROGRESS: 'info', COMPLETED: 'good', DROPPED: 'warn' }
export const OUTCOMES: Record<string, string> = {
  EMP_HEALTH_INS: '취업: 건강보험 직장가입자',
  EMP_OVERSEAS: '취업: 해외취업자',
  EMP_AGRICULTURE: '취업: 농림어업종사자',
  EMP_ARTIST: '취업: 개인창작활동종사자',
  EMP_FOUNDER: '취업: 1인 창(사)업자',
  EMP_FREELANCER: '취업: 프리랜서',
  EXC_FURTHER_STUDY: '제외: 진학자',
  EXC_MILITARY: '제외: 입대자',
  EXC_UNABLE: '제외: 취업불가능자',
  EXC_FOREIGN: '제외: 외국인유학생',
  EXC_APPROVED: '제외: 제외인정자',
  NOT_EMPLOYED: '미취업으로 확인됨',
  UNKNOWN_UNREGISTERED: '미상(미등록)',
  UNKNOWN_QUARANTINED: '미상(격리)',
}
// ISO 3166-2:KR. pipeline/codes.toml의 첫 이름과 같다
export const SIDO: Record<string, string> = {
  'KR-11': '서울', 'KR-26': '부산', 'KR-27': '대구', 'KR-28': '인천', 'KR-29': '광주', 'KR-30': '대전', 'KR-31': '울산', 'KR-41': '경기', 'KR-42': '강원',
  'KR-43': '충북', 'KR-44': '충남', 'KR-45': '전북', 'KR-46': '전남', 'KR-47': '경북', 'KR-48': '경남', 'KR-49': '제주', 'KR-50': '세종',
}

/** 볼 수 없는 항목을 '없음'으로 보여주지 않으려고 역할마다 정해 둔다. 막는 것은 RLS다 */
export const seesCourses = (role: Role) => role !== 'PROJECT_STAFF'
export const seesScores = (role: Role) => role === 'STUDENT' || role === 'PROFESSOR'

export type Filter = { q: string; department: string; status: string }
export type Listed = { student_key: string; student_no: string | null; full_name: string | null; department: string; status_code: string; grade_level: number | null; admission_year: number; graduated_on: string | null }

/** 목록과 내려받기가 함께 쓰는 열. 연락처와 성적은 넣지 않는다 */
export const COLUMNS = ['학번', '이름', '학과', '학적 상태', '학년', '입학연도', '졸업일']
/** 목록에서 줄을 세울 수 있는 열 */
export const SORTS: Record<string, string> = { no: 'student_no collate "C"', name: 'full_name collate "C"', department: 'd.name collate "C"', grade: "case when status_code in ('ENROLLED','ON_LEAVE') then grade_level end", admission: 'admission_year', graduated: 'graduated_on' }
export const cells = (s: Listed) => [s.student_no, s.full_name, s.department, STATUS[s.status_code] ?? s.status_code, grade(s), String(s.admission_year), s.graduated_on].map((v) => v ?? '–')
export const grade = (s: { status_code: string; grade_level: number | null }) => (s.grade_level && ['ENROLLED', 'ON_LEAVE'].includes(s.status_code) ? `${s.grade_level}학년` : null)

const MATCHED = `from svc.student s join svc.department d using (slot, university_id, department_key) left join svc.student_pii p using (slot, university_id, student_key)
  where ($1 = '' or starts_with(p.student_no, $1) or strpos(p.full_name, $1) > 0) and ($2 = '' or s.department_key = $2) and ($3 = '' or s.status_code = $3)`
const values = (f: Filter) => [f.q, f.department, f.status]

export async function count(db: PoolClient, filter: Filter): Promise<number> {
  return (await db.query(`select count(*)::int as n ${MATCHED}`, values(filter))).rows[0].n
}

/** 따로 고르지 않으면 학번 순서. size가 없으면 끝까지 */
export async function list(db: PoolClient, filter: Filter, page = 1, size: number | null = null, sort = ''): Promise<Listed[]> {
  const { rows } = await db.query<Listed>(
    `select student_key, student_no, full_name, d.name as department, status_code, grade_level, admission_year, graduated_on ${MATCHED} order by ${orderBy(SORTS, sort)} student_no collate "C", student_key limit $4 offset $5`,
    [...values(filter), size, (page - 1) * (size ?? 0)],
  )
  return rows
}

export async function departments(db: PoolClient): Promise<{ key: string; name: string }[]> {
  return (await db.query('select department_key as key, name from svc.department order by name collate "C"')).rows
}

/** 누구의 정보를 보았는지 남긴다 */
async function recordDetail(db: PoolClient, key: string) {
  await db.query(
    `insert into svc.access_log (university_id, user_id, role, student_key, resource) select svc.ctx_university(), svc.ctx_user(), svc.ctx_role(), $1::uuid, 'STUDENT_DETAIL'`,
    [key],
  )
}

/** 내려받을 학생을 모두 남긴다. 한 트랜잭션은 같은 시점의 것을 보므로 뒤이어 읽는 목록과 같은 학생이다 */
export async function recordDownload(db: PoolClient, filter: Filter) {
  await db.query(
    `insert into svc.access_log (university_id, user_id, role, student_key, resource) select svc.ctx_university(), svc.ctx_user(), svc.ctx_role(), student_key, 'STUDENT_DOWNLOAD' ${MATCHED}`,
    values(filter),
  )
}

export type Student = Listed & { college: string; phone: string | null; email: string | null }
const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/
export const isKey = (text: string) => UUID.test(text)

/** 학생 한 명. 없는 학생과 볼 수 없는 학생은 똑같이 null이고, 보여줄 때는 먼저 기록한다 */
export async function detail(db: PoolClient, role: Role, key: string) {
  if (!isKey(key)) return null
  const rows = async (query: string) => (await db.query(query, [key])).rows
  const [student] = (await rows(
    `select student_key, student_no, full_name, phone, email, d.name as department, d.college, status_code, grade_level, admission_year, graduated_on
     from svc.student s join svc.department d using (slot, university_id, department_key) left join svc.student_pii p using (slot, university_id, student_key) where s.student_key = $1`,
  )) as Student[]
  if (!student) return null
  await recordDetail(db, key)
  return {
    student,
    employment: (await rows('select survey_year, outcome_code, company_name, work_sido_code, employed_on from svc.employment where student_key = $1'))[0],
    internships: await rows(`select internship_id, c.name as company, year, started_on, ended_on, status_code from svc.internship i join svc.company c using (slot, university_id, company_key) where student_key = $1 order by started_on desc, internship_id`),
    programs: await rows('select participation_id, program_name, year, status_code from svc.program_participation where student_key = $1 order by year desc, program_name collate "C", participation_id'),
    courses: seesCourses(role)
      ? await rows(`select grade_id, course_name, year, term, credits, is_passed, raw_score, letter_grade from svc.grade_record r left join svc.grade_score g using (slot, university_id, grade_id, student_key)
          where student_key = $1 order by year desc, term desc, course_name collate "C", grade_id`)
      : null,
    lms: seesScores(role) ? await rows('select enrollment_id, course_name, status_code, progress_pct, completed_at from svc.lms_enrollment where student_key = $1 order by completed_at desc nulls first, course_name collate "C", enrollment_id') : null,
  }
}
