import { cookies } from 'next/headers'
import { redirect } from 'next/navigation'
import type { NextRequest } from 'next/server'
import { unseal } from '@/lib/session'
import { arrive, reason, ssoEnabled, type Trip, TRIP_COOKIE } from '@/lib/sso'
import { signIn } from '../sign-in'

/** 로그인 서버에서 돌아온 곳. 이 브라우저가 시작한 로그인의 응답만 받고, 한 번 쓴 값은 지운다 */
export async function GET(request: NextRequest) {
  const jar = await cookies()
  const trip = ssoEnabled() ? unseal<Trip>(jar.get(TRIP_COOKIE)?.value) : null
  jar.delete({ name: TRIP_COOKIE, path: '/login' })
  if (!trip) redirect('/login?error=sso')
  let subject: string | undefined
  try {
    subject = await arrive(request.nextUrl.search, trip)
  } catch (error) {
    console.error('SSO 로그인을 거부함:', reason(error))
  }
  if (!subject) redirect('/login?error=sso')
  redirect((await signIn(trip.issuer, subject)) ? '/dashboard' : '/login?error=account')
}
