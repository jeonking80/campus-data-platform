import * as oidc from 'openid-client'
import { type Provider, provider } from './db'
import { isDemo } from './demo'
import { setting } from './env'

/** 대학의 로그인 서버(OIDC)로 로그인한다. 인가 코드 방식에 PKCE, state, nonce를 모두 쓴다. 비밀번호와 토큰은 저장하지 않는다 */
export const ssoEnabled = () => !!process.env.APP_URL

/** 로그인 서버에 다녀오는 동안 브라우저에 맡기는 값 */
export type Trip = { issuer: string; state: string; nonce: string; verifier: string }
export const TRIP_COOKIE = 'login'
export const TRIP_SECONDS = 600

const app = (path: string) => new URL(path, setting('APP_URL'))
const callback = () => app('/login/callback').href

/** 등록한 발급자인지 DB에서 확인한 뒤, 로그인 서버의 주소와 공개 키의 위치를 읽는다 */
async function connect(issuer: string): Promise<oidc.Configuration> {
  const found: Provider | undefined = isDemo(issuer) ? undefined : await provider(issuer)
  if (!found) throw new Error('등록하지 않은 발급자')
  return discover(found.issuer, found.client_id)
}

const isLocal = (url: string) => URL.canParse(url) && ['localhost', '127.0.0.1'].includes(new URL(url).hostname)
/** http는 화면과 로그인 서버가 모두 이 PC에 있을 때만 허용한다. 실제 서버에서는 관리자가 그 서버 안의 주소를 등록할 수 없다 */
const plainAllowed = (issuer: string) => isLocal(issuer) && isLocal(process.env.APP_URL ?? '')

/** 로그인 서버의 설정을 읽는다. 서버가 스스로 밝힌 발급자가 적은 것과 한 글자라도 다르면 거부한다. 라이브러리는 설정 문서의 주소를 넣거나 끝에 /만 더한 것을 같다고 본다 */
async function discover(issuer: string, client: string): Promise<oidc.Configuration> {
  const url = new URL(issuer)
  const execute = [oidc.enableNonRepudiationChecks] // 토큰을 직접 받아 왔더라도 서명을 확인한다
  if (plainAllowed(issuer)) execute.push(oidc.allowInsecureRequests)
  const config = await oidc.discovery(url, client, undefined, oidc.None(), { execute, timeout: 10 })
  if (config.serverMetadata().issuer !== issuer) throw new Error('발급자가 다름')
  return config
}

/** 발급자로 쓸 수 있는 모양의 주소인가. 물음표 뒤와 사용자 이름은 발급자에 올 수 없다 */
export function isIssuer(text: string): boolean {
  if (!URL.canParse(text) || /[\s?#]/.test(text)) return false
  const url = new URL(text)
  return !url.username && !url.password && (url.protocol === 'https:' || (url.protocol === 'http:' && plainAllowed(text)))
}

/** 이 주소의 로그인 서버가 답하는가 */
export async function answers(issuer: string, client: string): Promise<boolean> {
  try {
    return !!(await discover(issuer, client))
  } catch (error) {
    console.error('등록하려는 로그인 서버를 확인하지 못함:', reason(error))
    return false
  }
}

/** 로그인 서버로 보낼 주소와, 돌아왔을 때 비교할 값 */
export async function depart(issuer: string): Promise<{ url: URL; trip: Trip }> {
  const config = await connect(issuer)
  const trip = { issuer, state: oidc.randomState(), nonce: oidc.randomNonce(), verifier: oidc.randomPKCECodeVerifier() }
  const url = oidc.buildAuthorizationUrl(config, {
    redirect_uri: callback(), scope: 'openid', state: trip.state, nonce: trip.nonce,
    code_challenge: await oidc.calculatePKCECodeChallenge(trip.verifier), code_challenge_method: 'S256',
  })
  return { url, trip }
}

/** 돌아온 응답과 토큰을 확인하고 사용자 식별값을 돌려준다. 대학과 역할은 토큰에 적혀 있어도 읽지 않는다 */
export async function arrive(search: string, trip: Trip): Promise<string> {
  const config = await connect(trip.issuer)
  const tokens = await oidc.authorizationCodeGrant(config, new URL(search, callback()), {
    expectedState: trip.state, expectedNonce: trip.nonce, pkceCodeVerifier: trip.verifier, idTokenExpected: true,
  })
  return tokens.claims()!.sub
}

/** 로그인 서버의 로그아웃 주소. 체험 로그인이거나 로그인 서버가 답하지 않으면 null */
export async function farewell(issuer: string): Promise<string | null> {
  if (!ssoEnabled() || isDemo(issuer)) return null
  try {
    return oidc.buildEndSessionUrl(await connect(issuer), { post_logout_redirect_uri: app('/login').href }).href
  } catch (error) {
    console.error('로그인 서버에서 로그아웃하지 못함:', reason(error))
    return null
  }
}

/** 기록에 남길 오류의 종류. 토큰과 사용자 식별값이 섞일 수 있는 문구는 남기지 않는다 */
export const reason = (error: unknown) => (error as { code?: string }).code ?? (error as Error).name
