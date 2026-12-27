import { ChevronRight } from 'lucide-react'
import type { Metadata } from 'next'
import { Emblem } from '@/components/icons'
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
    <main className="grid min-h-dvh place-items-center px-4 py-8">
      <div className="w-full max-w-[960px]">
        <div className="mb-6 flex items-center gap-3">
          <Emblem size={40} />
          <div>
            <h1>대학 성과 데이터 플랫폼</h1>
            <p className="notice text-[13px] text-muted">대학, 학생, 취업 정보는 모두 프로그램으로 만든 가상 데이터입니다. 공식 통계가 아닙니다.</p>
          </div>
        </div>
        {message && (
          <p className="alert mb-4" role="alert">
            {message}
          </p>
        )}
        {choices.length > 0 && (
          <section className="mb-6" aria-labelledby="sso">
            <h2 id="sso" className="mb-2.5">
              소속 대학의 계정으로 로그인
            </h2>
            <div className="grid gap-2.5 sm:grid-cols-3">
              {choices.map(({ issuer, university_name }) => (
                // 다른 서버로 보내는 주소라 미리 읽지 않는 일반 링크를 쓴다
                <a key={issuer} className="button min-h-11" href={`/login/sso?issuer=${encodeURIComponent(issuer)}`}>
                  {university_name ?? '플랫폼 운영'}
                </a>
              ))}
            </div>
          </section>
        )}
        {groups.length > 0 && (
          <form action={demoLogin}>
            <h2 className="mb-2.5">체험할 역할을 고르세요</h2>
            <div className="choices grid items-start gap-3.5 md:grid-cols-3">
              {groups.map(({ university, accounts }) => (
                <fieldset key={university} className="card overflow-hidden p-0!">
                  <legend className="float-left w-full border-b border-line px-4 py-2.5 font-semibold">{university}</legend>
                  <div className="clear-both divide-y divide-line">
                    {accounts.map((a) => (
                      // 설명을 단추 안에 넣으면 단추의 이름이 길어진다. 누르는 곳은 CSS가 칸 전체로 넓힌다
                      <div key={a.id} className="group relative flex items-center gap-2 px-4 py-2.5 transition-colors hover:bg-sunken">
                        <div className="min-w-0 flex-1">
                          <button
                            type="submit"
                            className="block text-left font-semibold after:absolute after:inset-0 focus-visible:outline-0 focus-visible:after:outline-2 focus-visible:after:-outline-offset-2 focus-visible:after:outline-brand"
                            name="account"
                            value={a.id}
                            aria-label={`${university} ${a.role}`}
                            aria-describedby={`${a.id}-work`}
                          >
                            {a.role}
                          </button>
                          <span className="block text-xs text-muted" id={`${a.id}-work`}>
                            {a.work}
                          </span>
                        </div>
                        <ChevronRight className="flex-none text-muted" size={16} aria-hidden="true" />
                      </div>
                    ))}
                  </div>
                </fieldset>
              ))}
            </div>
          </form>
        )}
        {!choices.length && !groups.length && <p className="alert">로그인할 방법이 아직 설정되지 않았습니다.</p>}
      </div>
    </main>
  )
}
