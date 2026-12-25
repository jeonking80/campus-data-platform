import { Pool, type PoolClient, types } from 'pg'
import { setting } from './env'
import type { Session } from './session'

types.setTypeParser(types.builtins.DATE, (text) => text) // 시간대에 따라 하루가 어긋나지 않게 문자열로 둔다

export const ROLES = {
  STUDENT: '학생',
  PROFESSOR: '교수',
  CAREER_STAFF: '취업지원 담당자',
  PROJECT_STAFF: '사업단 담당자',
  UNIV_ADMIN: '대학 관리자',
  PLATFORM_ADMIN: '플랫폼 관리자',
  DATA_OPERATOR: '데이터 운영자',
} as const

export type User = { userId: number; role: keyof typeof ROLES }

const shared = globalThis as { pool?: Pool }

function pool(): Pool {
  if (!shared.pool) {
    shared.pool = new Pool({ connectionString: setting('DATABASE_URL'), max: 5, idleTimeoutMillis: 10_000, connectionTimeoutMillis: 10_000 })
    // 쉬고 있던 접속이 끊긴 것. 다음 요청이 새로 접속한다
    shared.pool.on('error', () => console.error('쉬고 있던 DB 접속이 끊어짐'))
  }
  return shared.pool
}

/**
 * 로그인한 사용자의 권한으로 읽는다. 사용자 문맥은 이 함수에서만 설정한다 (데이터 설계서 10장).
 * 문맥은 트랜잭션이 끝나면 사라지므로 접속을 다시 써도 앞사람의 권한이 남지 않는다.
 * 한 화면의 조회를 모두 work 안에서 하면 도중에 게시가 바뀌어도 옛 값과 새 값이 섞이지 않는다.
 * 계정이 없거나 막혔으면 null.
 */
export async function asUser<T>(session: Session, work: (db: PoolClient, user: User) => Promise<T>): Promise<T | null> {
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
