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
export const INDUSTRY = { href: '/industry', name: '산학협력 성과' }
export const COMPANIES = { href: '/industry/companies', name: '참여 기업' }
export const UPLOAD = { href: '/industry/upload', name: '실적 파일 올리기' }
export const OPERATIONS = { href: '/operations', name: '데이터 운영' }
export const STUDENTS = { href: '/students', name: '학생 관리' }
export const AI = { href: '/ai', name: 'AI 분석' }
export const MINE = { href: '/students', name: '내 정보' }
export const ADMIN = { href: '/admin', name: '시스템 관리' }

export type Screen = { href: string; name: string }

/** 역할마다 볼 수 있는 화면. 첫 번째가 시작 화면. 화면을 숨기는 것일 뿐이고 데이터는 RLS가 막는다 */
export function screens(role: Role): Screen[] {
  switch (role) {
    case 'STUDENT':
      return [MINE]
    case 'UNIV_ADMIN':
      return [DASHBOARD, INDUSTRY, OPERATIONS, AI, ADMIN]
    case 'PROJECT_STAFF':
      return [DASHBOARD, INDUSTRY, STUDENTS, AI]
    case 'DATA_OPERATOR':
      return [OPERATIONS]
    case 'PLATFORM_ADMIN':
      return [ADMIN]
    default:
      return [DASHBOARD, STUDENTS, AI]
  }
}

export const UNIVERSITIES = { href: '/admin/universities', name: '대학' }
export const SSO = { href: '/admin/sso', name: 'SSO 설정' }
export const ACCOUNTS = { href: '/admin/accounts', name: '계정' }
export const ACCESS = { href: '/admin/access', name: '열람 기록' }
export const CHANGES = { href: '/admin/changes', name: '변경 이력' }

/** 시스템 관리 안의 화면 */
export function sections(role: Role): Screen[] {
  if (role === 'UNIV_ADMIN') return [ACCOUNTS, ACCESS, CHANGES]
  if (role === 'PLATFORM_ADMIN') return [UNIVERSITIES, SSO, ACCOUNTS, CHANGES]
  return []
}
