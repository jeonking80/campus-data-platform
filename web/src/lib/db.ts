import { attachDatabasePool } from '@vercel/functions'
import { Pool, type PoolClient, types } from 'pg'
import { demoEnabled, isDemo } from './demo'
import { setting } from './env'
import type { Role } from './roles'
import type { Session } from './session'

types.setTypeParser(types.builtins.DATE, (text) => text) // 시간대에 따라 하루가 어긋나지 않게 문자열로 둔다

export type User = { userId: number; role: Role }

const shared = globalThis as { pool?: Pool }

function pool(): Pool {
  if (!shared.pool) {
    shared.pool = new Pool({ connectionString: setting('DATABASE_URL'), max: 5, idleTimeoutMillis: 10_000, connectionTimeoutMillis: 10_000 })
    attachDatabasePool(shared.pool) // Vercel이 함수를 멈추기 전에 쉬는 접속을 닫는다. 다른 곳에서는 아무 일도 하지 않는다
    // 쉬고 있던 접속이 끊긴 것. 다음 요청이 새로 접속한다
    shared.pool.on('error', () => console.error('쉬고 있던 DB 접속이 끊어짐'))
  }
  return shared.pool
}

/**
 * 로그인한 사용자의 권한으로 읽는다. 사용자 문맥은 이 함수에서만 설정한다 (데이터 설계서 10장).
 * 문맥은 트랜잭션이 끝나면 사라지므로 접속을 다시 써도 앞사람의 권한이 남지 않는다.
 * 한 화면의 조회를 모두 work 안에서 하면 도중에 게시가 바뀌어도 옛 값과 새 값이 섞이지 않는다.
 * 계정이 없거나 막혔으면 null. 체험 로그인을 끄면 이미 로그인한 체험 계정도 막힌다.
 */
export async function asUser<T>(session: Session, work: (db: PoolClient, user: User) => Promise<T>): Promise<T | null> {
  if (isDemo(session) && !demoEnabled()) return null
  const db = await pool().connect()
  let broken = false
  try {
    await db.query('begin isolation level repeatable read read only')
    const { rows } = await db.query(
      `select user_id, role, set_config('app.user_id', user_id::text, true), set_config('app.role', role, true),
         set_config('app.university_id', coalesce(university_id::text, ''), true), set_config('app.person_key', coalesce(person_key::text, ''), true)
       from svc.auth_lookup($1, $2)`,
      [session.issuer, session.subject],
    )
    const user = rows[0]
    const result = user ? await work(db, { userId: user.user_id, role: user.role }) : null
    await db.query('commit')
    return result
  } catch (error) {
    await db.query('rollback').catch(() => (broken = true))
    throw error
  } finally {
    db.release(broken) // 되돌리지 못한 접속은 다시 쓰지 않는다
  }
}
