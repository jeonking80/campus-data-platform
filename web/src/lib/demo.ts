import { ROLES, type Role } from './roles'

/** 공개 데모의 체험 계정. DB에는 python -m pipeline.service_db --demo가 같은 이름으로 만든다 */
const UNIVERSITIES = { GAON: '가온대학교', NURI: '누리대학교' }
const SUBJECTS = ['UNIV_ADMIN', 'CAREER_STAFF', 'PROJECT_STAFF', 'PROFESSOR', 'STUDENT'] as const
const DEMO = 'demo:'
/** 그 역할로 할 수 있는 일. 로그인 화면에서 단추 아래에 적는다 */
const WORK: Partial<Record<Role, string>> = {
  UNIV_ADMIN: '대학 전체 성과와 데이터 품질, 계정 관리',
  CAREER_STAFF: '전체 학생의 취업과 이수 현황 확인',
  PROJECT_STAFF: '사업 목표 점검, 참여 기업과 실습 관리',
  PROFESSOR: '소속 학과 성과와 담당 학생 확인',
  STUDENT: '내 학사, 취업, 비교과 이력 확인',
  PLATFORM_ADMIN: '대학과 로그인 서버, 관리자 계정 등록',
  DATA_OPERATOR: '수집 실행과 격리 사유, 게시 상태 점검',
}

export const demoEnabled = () => process.env.DEMO_LOGIN === '1'
export const isDemo = (issuer: string) => issuer.startsWith(DEMO)

export type DemoAccount = { id: string; issuer: string; subject: string; role: string; work: string }

/** 체험 로그인을 켜지 않았으면 비어 있다 */
export function demoGroups(): { university: string; accounts: DemoAccount[] }[] {
  if (!demoEnabled()) return []
  const account = (code: string, subject: Role) => ({ id: `${code}:${subject}`, issuer: `${DEMO}${code}`, subject, role: ROLES[subject], work: WORK[subject] ?? '' })
  return [
    ...Object.entries(UNIVERSITIES).map(([code, university]) => ({ university, accounts: SUBJECTS.map((s) => account(code, s)) })),
    { university: '플랫폼', accounts: [account('PLATFORM', 'PLATFORM_ADMIN'), account('PLATFORM', 'DATA_OPERATOR')] },
  ]
}

export const demoAccount = (id: unknown) => demoGroups().flatMap((g) => g.accounts).find((a) => a.id === id)
