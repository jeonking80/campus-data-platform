import { ROLES } from './roles'

/** 공개 데모의 체험 계정. DB에는 python -m pipeline.service_db --demo가 같은 이름으로 만든다 */
const UNIVERSITIES = { GAON: '가온대학교', NURI: '누리대학교' }
const SUBJECTS = ['UNIV_ADMIN', 'CAREER_STAFF', 'PROJECT_STAFF', 'PROFESSOR', 'STUDENT'] as const
const DEMO = 'demo:'

export const demoEnabled = () => process.env.DEMO_LOGIN === '1'
export const isDemo = (issuer: string) => issuer.startsWith(DEMO)

export type DemoAccount = { id: string; issuer: string; subject: string; role: string }

/** 체험 로그인을 켜지 않았으면 비어 있다 */
export function demoGroups(): { university: string; accounts: DemoAccount[] }[] {
  if (!demoEnabled()) return []
  const account = (code: string, subject: keyof typeof ROLES) => ({ id: `${code}:${subject}`, issuer: `${DEMO}${code}`, subject, role: ROLES[subject] })
  return [
    ...Object.entries(UNIVERSITIES).map(([code, university]) => ({ university, accounts: SUBJECTS.map((s) => account(code, s)) })),
    { university: '플랫폼', accounts: [account('PLATFORM', 'PLATFORM_ADMIN'), account('PLATFORM', 'DATA_OPERATOR')] },
  ]
}

export const demoAccount = (id: unknown) => demoGroups().flatMap((g) => g.accounts).find((a) => a.id === id)
