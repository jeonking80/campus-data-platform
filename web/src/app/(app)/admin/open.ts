import { notFound } from 'next/navigation'
import type { PoolClient } from 'pg'
import { asCurrentUser } from '@/lib/current'
import type { User } from '@/lib/db'
import { type Screen, sections } from '@/lib/roles'

/** 이 화면이 있는 역할만 읽는다. 시스템 관리의 다른 화면만 볼 수 있는 역할에게는 없는 주소다. 아무것도 볼 수 없는 역할에게는 layout이 안내한다 */
export async function open<T>(screen: Screen, work: (db: PoolClient, user: User) => Promise<T>): Promise<T | null> {
  const found = await asCurrentUser(async (db, user) => (sections(user.role).includes(screen) ? { shown: true as const, value: await work(db, user) } : { shown: false as const, outsider: !sections(user.role).length }))
  if (found.shown) return found.value
  if (found.outsider) return null
  notFound()
}
