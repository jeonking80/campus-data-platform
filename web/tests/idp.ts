import { createHash, createPublicKey, generateKeyPairSync, type KeyObject, randomUUID, sign } from 'node:crypto'
import { createServer } from 'node:http'
import type { AddressInfo } from 'node:net'

const pair = () => generateKeyPairSync('rsa', { modulusLength: 2048 }).privateKey
const b64 = (value: unknown) => Buffer.from(JSON.stringify(value)).toString('base64url')

export type Claims = Record<string, unknown>

/** 서명한 토큰. alg: none이면 서명이 비어 있다 */
export function jwt(claims: Claims, key: KeyObject, header: Claims = {}): string {
  const head = { alg: 'RS256', kid: 'k1', typ: 'JWT', ...header }
  const body = `${b64(head)}.${b64(claims)}`
  return `${body}.${head.alg === 'none' ? '' : sign('sha256', Buffer.from(body), key).toString('base64url')}`
}

/** 시험용 로그인 서버. 대학의 로그인 서버처럼 답하고, 시험마다 잘못된 답을 하게 바꿀 수 있다 */
export async function idp() {
  const key = pair()
  const codes = new Map<string, URLSearchParams>()
  const it = {
    issuer: '',
    key,
    other: pair(),
    subject: 'someone',
    /** 토큰의 내용, 토큰, 돌려보내는 주소를 바꾼다 */
    claims: (c: Claims): Claims => c,
    token: (c: Claims): string => jwt(c, key),
    back: (url: URL): URL => url,
    asked: [] as URLSearchParams[],
    exchanged: 0,
    close: () => new Promise((done) => server.close(done).closeAllConnections()),
  }
  const server = createServer(async (request, response) => {
    const url = new URL(request.url ?? '/', it.issuer)
    const json = (value: unknown, status = 200) => response.writeHead(status, { 'content-type': 'application/json' }).end(JSON.stringify(value))
    if (url.pathname === '/.well-known/openid-configuration')
      return json({
        issuer: it.issuer, authorization_endpoint: `${it.issuer}/auth`, token_endpoint: `${it.issuer}/token`, jwks_uri: `${it.issuer}/keys`, end_session_endpoint: `${it.issuer}/logout`,
        response_types_supported: ['code'], subject_types_supported: ['public'], id_token_signing_alg_values_supported: ['RS256'], code_challenge_methods_supported: ['S256'],
      })
    if (url.pathname === '/keys') return json({ keys: [{ ...createPublicKey(key).export({ format: 'jwk' }), kid: 'k1', use: 'sig', alg: 'RS256' }] })
    if (url.pathname === '/auth') {
      it.asked.push(url.searchParams)
      const code = randomUUID()
      codes.set(code, url.searchParams)
      const back = new URL(url.searchParams.get('redirect_uri') as string)
      back.searchParams.set('code', code)
      back.searchParams.set('state', url.searchParams.get('state') as string)
      return response.writeHead(302, { location: it.back(back).href }).end()
    }
    if (url.pathname === '/token') {
      let text = ''
      for await (const chunk of request) text += chunk
      const form = new URLSearchParams(text)
      const asked = codes.get(form.get('code') ?? '')
      codes.delete(form.get('code') ?? '')
      const verified = asked?.get('code_challenge') === createHash('sha256').update(form.get('code_verifier') ?? '').digest('base64url')
      if (!asked || !verified || form.get('redirect_uri') !== asked.get('redirect_uri')) return json({ error: 'invalid_grant' }, 400)
      it.exchanged++
      const now = Math.floor(Date.now() / 1000)
      const claims = it.claims({ iss: it.issuer, sub: it.subject, aud: asked.get('client_id'), nonce: asked.get('nonce'), iat: now, exp: now + 300 })
      return json({ access_token: 'x', token_type: 'Bearer', expires_in: 300, id_token: it.token(claims) })
    }
    if (url.pathname === '/logout') {
      it.asked.push(url.searchParams)
      return response.writeHead(302, { location: url.searchParams.get('post_logout_redirect_uri') as string }).end()
    }
    response.writeHead(404).end()
  })
  await new Promise<void>((done) => server.listen(0, '127.0.0.1', done))
  it.issuer = `http://127.0.0.1:${(server.address() as AddressInfo).port}`
  return it
}
