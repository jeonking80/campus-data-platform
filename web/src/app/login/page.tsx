import type { Metadata } from 'next'
import { providers } from '@/lib/db'
import { demoGroups } from '@/lib/demo'
import { ssoEnabled } from '@/lib/sso'
import { demoLogin } from './actions'

export const metadata: Metadata = { title: '로그인' }
export const dynamic = 'force-dynamic' // 고를 대학을 DB에서 읽으므로 빌드할 때 미리 만들지 않는다

const ERRORS: Record<string, string> = {
  account: '이 계정으로 로그인하지 못했습니다. 계정이 없거나 사용이 중지됐습니다.',
  sso: '대학 계정으로 로그인하지 못했습니다. 처음부터 다시 시도해 주세요.',
}

export default async function Login({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const groups = demoGroups()
  const choices = ssoEnabled() ? await providers() : []
  const message = ERRORS[(await searchParams).error ?? '']
  return (
    <main className="login">
      <h1>대학 성과 데이터 플랫폼</h1>
      <p className="lead">학사, LMS, 취업, 산학협력 데이터를 매일 모아 검증하고 성과를 집계합니다.</p>
      <p className="notice">대학, 학생, 취업 정보는 모두 프로그램으로 만든 가상 데이터입니다. 공식 통계가 아닙니다.</p>
      {message && (
        <p className="alert" role="alert">
          {message}
        </p>
      )}
      {choices.length > 0 && (
        <section aria-labelledby="sso">
          <h2 id="sso">소속 대학의 계정으로 로그인</h2>
          <div className="choices">
            {choices.map(({ issuer, university_name }) => (
              // 다른 서버로 보내는 주소라 미리 읽지 않는 일반 링크를 쓴다
              <a key={issuer} href={`/login/sso?issuer=${encodeURIComponent(issuer)}`}>
                {university_name ?? '플랫폼 운영'}
              </a>
            ))}
          </div>
        </section>
      )}
      {groups.length > 0 && (
        <form action={demoLogin}>
          <h2>체험할 역할을 고르세요</h2>
          <div className="choices">
            {groups.map(({ university, accounts }) => (
              <fieldset key={university}>
                <legend>{university}</legend>
                {accounts.map((a) => (
                  <button key={a.id} type="submit" name="account" value={a.id} aria-label={`${university} ${a.role}`}>
                    {a.role}
                  </button>
                ))}
              </fieldset>
            ))}
          </div>
        </form>
      )}
      {!choices.length && !groups.length && <p className="alert">로그인할 방법이 아직 설정되지 않았습니다.</p>}
    </main>
  )
}
