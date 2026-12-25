import { cookies } from 'next/headers'
import { redirect } from 'next/navigation'
import type { PoolClient } from 'pg'
import { asUser, type User } from './db'
import { COOKIE, open } from './session'

/** 지금 요청한 사용자의 권한으로 읽는다. 로그인하지 않았거나 계정이 막혔으면 로그인 화면으로 보낸다 */
export async function asCurrentUser<T>(work: (db: PoolClient, user: User) => Promise<T>): Promise<T> {
  const session = open((await cookies()).get(COOKIE)?.value)
  const result = session && (await asUser(session, async (db, user) => ({ value: await work(db, user) })))
  if (!result) redirect('/login')
  return result.value
}
