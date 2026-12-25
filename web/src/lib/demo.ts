import { ROLES } from './db'
import type { Session } from './session'

/** 공개 데모의 체험 계정. DB에는 python -m pipeline.service_db --demo가 같은 이름으로 만든다 */
const UNIVERSITIES = { GAON: '가온대학교', NURI: '누리대학교' }
const SUBJECTS = ['UNIV_ADMIN', 'CAREER_STAFF', 'PROJECT_STAFF'] as const

export type DemoAccount = Session & { id: string; role: string }

/** 체험 로그인을 켜지 않았으면 비어 있다 */
export function demoGroups(): { university: string; accounts: DemoAccount[] }[] {
  if (process.env.DEMO_LOGIN !== '1') return []
  return Object.entries(UNIVERSITIES).map(([code, university]) => ({
    university,
    accounts: SUBJECTS.map((subject) => ({ id: `${code}:${subject}`, issuer: `demo:${code}`, subject, role: ROLES[subject] })),
  }))
}

export const demoAccount = (id: unknown) => demoGroups().flatMap((g) => g.accounts).find((a) => a.id === id)
