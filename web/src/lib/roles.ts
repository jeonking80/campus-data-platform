export const ROLES = {
  STUDENT: '학생',
  PROFESSOR: '교수',
  CAREER_STAFF: '취업지원 담당자',
  PROJECT_STAFF: '사업단 담당자',
  UNIV_ADMIN: '대학 관리자',
  PLATFORM_ADMIN: '플랫폼 관리자',
  DATA_OPERATOR: '데이터 운영자',
} as const

export type Role = keyof typeof ROLES

export const DASHBOARD = { href: '/dashboard', name: '통합 대시보드' }
export const OPERATIONS = { href: '/operations', name: '데이터 운영' }
export const STUDENTS = { href: '/students', name: '학생 관리' }
export const MINE = { href: '/students', name: '내 정보' }

/** 역할마다 볼 수 있는 화면. 첫 번째가 시작 화면. 화면을 숨기는 것일 뿐이고 데이터는 RLS가 막는다 */
export function screens(role: Role): { href: string; name: string }[] {
  switch (role) {
    case 'STUDENT':
      return [MINE]
    case 'UNIV_ADMIN':
      return [DASHBOARD, OPERATIONS]
    case 'DATA_OPERATOR':
      return [OPERATIONS]
    case 'PLATFORM_ADMIN':
      return [] // 대학에 속하지 않는다. 관리 화면은 다음 작업에서 만든다
    default:
      return [DASHBOARD, STUDENTS]
  }
}
