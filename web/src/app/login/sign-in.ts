import { cookies } from 'next/headers'
import { endSession, startSession } from '@/lib/db'
import { forgetSearches } from '@/lib/search'
import { COOKIE, cookieOptions, HOURS } from '@/lib/session'

/** 확인을 마친 사용자로 로그인한다. 늘 새 토큰을 만들고, 이 브라우저의 앞 세션은 끝낸다. 계정이 없거나 막혔으면 false */
export async function signIn(issuer: string, subject: string): Promise<boolean> {
  const token = await startSession(issuer, subject)
  if (!token) return false
  const jar = await cookies()
  const before = jar.get(COOKIE)?.value
  if (before) await endSession(before)
  await forgetSearches()
  jar.set(COOKIE, token, cookieOptions('/', HOURS * 3600))
  return true
}
