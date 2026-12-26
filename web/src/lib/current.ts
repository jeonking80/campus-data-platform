import { cookies } from 'next/headers'
import { redirect } from 'next/navigation'
import { asUser } from './db'
import { COOKIE } from './session'

type Work<T> = Parameters<typeof asUser<T>>[1]

/** 지금 요청한 사용자의 권한으로 읽는다. 로그인하지 않았거나 계정이 막혔으면 null */
export async function tryCurrentUser<T>(work: Work<T>, write = false): Promise<{ value: T } | null> {
  const token = (await cookies()).get(COOKIE)?.value
  return token ? asUser(token, async (db, user) => ({ value: await work(db, user) }), write) : null
}

/** 위와 같고, 볼 수 없으면 로그인 화면으로 보낸다 */
export async function asCurrentUser<T>(work: Work<T>, write = false): Promise<T> {
  const result = await tryCurrentUser(work, write)
  if (!result) redirect('/login')
  return result.value
}
