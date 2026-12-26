import { createHash, createHmac, randomBytes, timingSafeEqual } from 'node:crypto'
import { setting } from './env'

/** 로그인 세션. 쿠키에는 뜻이 없는 무작위 값만 있고, 누구인지와 만료 시각은 DB에 있다 (데이터 설계서 10장) */
export const COOKIE = 'session'
export const HOURS = 8 // svc.login_session의 만료 시각과 같다

export const newToken = () => randomBytes(32).toString('base64url')
export const hash = (token: string) => createHash('sha256').update(token).digest()

/** 쿠키의 공통 설정. 스크립트가 읽지 못하고, 다른 사이트가 보내는 요청에는 붙지 않는다 */
export const cookieOptions = (path: string, seconds: number) => ({ httpOnly: true, sameSite: 'lax', secure: process.env.NODE_ENV === 'production', path, maxAge: seconds }) as const

const sign = (body: string) => createHmac('sha256', setting('SESSION_SECRET')).update(body).digest()

/** 로그인 서버에 다녀오는 동안 브라우저에 맡기는 값. 고치지 못하게 서명한다 */
export function seal(value: object, seconds: number, now = Date.now()): string {
  const body = Buffer.from(JSON.stringify({ value, expires: now + seconds * 1000 })).toString('base64url')
  return `${body}.${sign(body).toString('base64url')}`
}

/** 서명이 맞고 기한이 남은 것만 돌려준다 */
export function unseal<T>(text: string | undefined, now = Date.now()): T | null {
  const [body, mark, ...rest] = text?.split('.') ?? []
  if (!body || !mark || rest.length) return null
  const want = sign(body)
  const got = Buffer.from(mark, 'base64url')
  if (got.length !== want.length || !timingSafeEqual(got, want)) return null
  const { value, expires } = JSON.parse(Buffer.from(body, 'base64url').toString())
  return expires > now ? value : null
}
