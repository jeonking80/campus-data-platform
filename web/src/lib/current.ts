import { isIP } from 'node:net'
import { cookies, headers } from 'next/headers'
import { redirect } from 'next/navigation'
import { asUser, type Mode } from './db'
import { COOKIE } from './session'

type Work<T> = Parameters<typeof asUser<T>>[1]

/** 접속한 주소. 맨 뒤의 것만 바로 앞의 프록시가 적은 값이고, 그 앞은 접속한 사람이 꾸밀 수 있다 */
export function clientIp(forwarded: string | null): string {
  const last = forwarded?.split(',').at(-1)?.trim() ?? ''
  return isIP(last) ? last.replace(/^::ffff:(?=\d+\.)/i, '') : ''
}

/** 지금 요청한 사용자의 권한으로 읽는다. 로그인하지 않았거나 계정이 막혔으면 null */
export async function tryCurrentUser<T>(work: Work<T>, mode: Mode = 'read'): Promise<{ value: T } | null> {
  const token = (await cookies()).get(COOKIE)?.value
  return token ? asUser(token, async (db, user) => ({ value: await work(db, user) }), mode, clientIp((await headers()).get('x-forwarded-for'))) : null
}

/** 위와 같고, 볼 수 없으면 로그인 화면으로 보낸다 */
export async function asCurrentUser<T>(work: Work<T>, mode: Mode = 'read'): Promise<T> {
  const result = await tryCurrentUser(work, mode)
  if (!result) redirect('/login')
  return result.value
}
