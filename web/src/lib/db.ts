import { attachDatabasePool } from '@vercel/functions'
import { DatabaseError, Pool, type PoolClient, types } from 'pg'
import { demoEnabled, isDemo } from './demo'
import { setting } from './env'
import type { Role } from './roles'
import { hash, newToken } from './session'

types.setTypeParser(types.builtins.DATE, (text) => text) // 시간대에 따라 하루가 어긋나지 않게 문자열로 둔다

export type User = { userId: number; role: Role; issuer: string; demo: boolean }
/** read: 보기만 한다. log: 보면서 열람 기록을 남긴다. manage: 관리 화면에서 바꾼다 */
export type Mode = 'read' | 'log' | 'manage'

/** 체험 계정은 여러 사람이 함께 쓴다. 한 사람이 바꾸면 다른 사람의 화면이 바뀌므로 관리 화면은 보기만 한다 */
export class DemoReadOnly extends Error {}

/** 체험 계정이 한 시간에 내려받을 수 있는 양을 넘었다. DB의 트리거가 정한다 */
export const overLimit = (error: unknown) => (error as { code?: string }).code === 'DL001'

const shared = globalThis as { pool?: Pool }

function pool(): Pool {
  if (!shared.pool) {
    shared.pool = new Pool({ connectionString: setting('DATABASE_URL'), max: 5, idleTimeoutMillis: 10_000, connectionTimeoutMillis: 10_000, keepAlive: true })
    attachDatabasePool(shared.pool) // Vercel이 함수를 멈추기 전에 쉬는 접속을 닫는다. 다른 곳에서는 아무 일도 하지 않는다
    // 쉬고 있던 접속이 끊긴 것. 다음 요청이 새로 접속한다
    shared.pool.on('error', () => console.error('쉬고 있던 DB 접속이 끊어짐'))
  }
  return shared.pool
}

export type Provider = { issuer: string; client_id: string }

/** 등록한 발급자의 설정. 정확히 같은 것만 찾는다 */
export async function provider(issuer: string): Promise<Provider | undefined> {
  return (await pool().query('select issuer, client_id from svc.sso_lookup($1)', [issuer])).rows[0]
}

/** 로그인 화면에서 고르는 대학 */
export async function providers(): Promise<{ issuer: string; university_name: string | null }[]> {
  return (await pool().query('select issuer, university_name from svc.sso_choices()')).rows
}

/** 확인을 마친 사용자의 새 세션. 돌려준 토큰은 쿠키에만 둔다. 계정이 없거나 막혔으면 null */
export async function startSession(issuer: string, subject: string): Promise<string | null> {
  const token = newToken()
  const { rows } = await pool().query('select svc.start_session($1, $2, $3) as made', [issuer, subject, hash(token)])
  return rows[0].made ? token : null
}

/** 세션을 끝낸다. 복사해 둔 쿠키도 쓸 수 없게 된다. 끝낸 세션의 발급자를 돌려준다 */
export async function endSession(token: string): Promise<string | null> {
  return (await pool().query('select svc.end_session($1) as issuer', [hash(token)])).rows[0].issuer
}

/** DB 오류에는 행의 내용과 입력한 값이 들어 있을 수 있다. 서버 기록에 남지 않도록 종류만 남긴다 */
const nameless = (error: unknown) => (error instanceof DatabaseError ? Object.assign(new Error(`DB 오류 ${error.code}`), { code: error.code }) : error)

/**
 * 로그인한 사용자의 권한으로 읽는다. 사용자 문맥은 이 함수에서만 설정한다 (데이터 설계서 10장).
 * 문맥은 트랜잭션이 끝나면 사라지므로 접속을 다시 써도 앞사람의 권한이 남지 않는다.
 * 한 화면의 조회를 모두 work 안에서 하면 도중에 게시가 바뀌어도 옛 값과 새 값이 섞이지 않는다.
 * 세션이 없거나 끝났거나 계정이 막혔으면 null. 체험 로그인을 끄면 이미 로그인한 체험 계정도 막힌다.
 * 기록과 조회가 한 트랜잭션이므로 기록에 실패하면 아무것도 돌려주지 않는다.
 * ip는 열람 기록과 변경 이력에 남는다. 체험 계정은 공개 데모를 찾은 실제 사람의 주소이므로 남기지 않는다.
 */
export async function asUser<T>(token: string, work: (db: PoolClient, user: User) => Promise<T>, mode: Mode = 'read', ip = ''): Promise<T | null> {
  const db = await pool().connect()
  let broken = false
  try {
    await db.query(`begin isolation level repeatable read ${mode === 'read' ? 'read only' : 'read write'}`)
    const { rows } = await db.query(
      `select user_id, role, issuer, set_config('app.user_id', user_id::text, true), set_config('app.role', role, true),
         set_config('app.university_id', coalesce(university_id::text, ''), true), set_config('app.person_key', coalesce(person_key::text, ''), true),
         set_config('app.client_ip', case when issuer like 'demo:%' then '' else $2 end, true)
       from svc.session_lookup($1)`,
      [hash(token), ip],
    )
    const user = rows[0] && (demoEnabled() || !isDemo(rows[0].issuer)) ? rows[0] : null
    const demo = !!user && isDemo(user.issuer)
    if (demo && mode === 'manage') throw new DemoReadOnly()
    const result = user ? await work(db, { userId: user.user_id, role: user.role, issuer: user.issuer, demo }) : null
    await db.query('commit')
    return result
  } catch (error) {
    await db.query('rollback').catch(() => (broken = true))
    throw nameless(error)
  } finally {
    db.release(broken) // 되돌리지 못한 접속은 다시 쓰지 않는다
  }
}
