import { createHmac, timingSafeEqual } from 'node:crypto'
import { setting } from './env'

/** 로그인한 사용자가 누구인지만 담는다. 대학과 역할은 요청마다 DB에서 다시 읽으므로, 계정을 막으면 바로 적용된다 */
export type Session = { issuer: string; subject: string }

export const COOKIE = 'session'
export const HOURS = 8

const sign = (body: string) => createHmac('sha256', setting('SESSION_SECRET')).update(body).digest()

export function seal(session: Session, now = Date.now()): string {
  const body = Buffer.from(JSON.stringify({ ...session, expires: now + HOURS * 3_600_000 })).toString('base64url')
  return `${body}.${sign(body).toString('base64url')}`
}

/** 서명이 맞고 기한이 남은 것만 돌려준다 */
export function open(token: string | undefined, now = Date.now()): Session | null {
  const [body, mark, ...rest] = token?.split('.') ?? []
  if (!body || !mark || rest.length) return null
  const want = sign(body)
  const got = Buffer.from(mark, 'base64url')
  if (got.length !== want.length || !timingSafeEqual(got, want)) return null
  const { issuer, subject, expires } = JSON.parse(Buffer.from(body, 'base64url').toString())
  return expires > now ? { issuer, subject } : null
}
