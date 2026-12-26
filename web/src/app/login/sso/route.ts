import { cookies } from 'next/headers'
import { redirect } from 'next/navigation'
import type { NextRequest } from 'next/server'
import { cookieOptions, seal } from '@/lib/session'
import { depart, reason, ssoEnabled, TRIP_COOKIE, TRIP_SECONDS } from '@/lib/sso'

/** 고른 대학의 로그인 서버로 보낸다 */
export async function GET(request: NextRequest) {
  const issuer = request.nextUrl.searchParams.get('issuer')
  if (!ssoEnabled() || !issuer) redirect('/login?error=sso')
  let url = '/login?error=sso'
  try {
    const start = await depart(issuer)
    ;(await cookies()).set(TRIP_COOKIE, seal(start.trip, TRIP_SECONDS), cookieOptions('/login', TRIP_SECONDS))
    url = start.url.href
  } catch (error) {
    console.error('로그인 서버에 연결하지 못함:', reason(error))
  }
  redirect(url)
}
