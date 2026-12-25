import type { Metadata } from 'next'
import { demoGroups } from '@/lib/demo'
import { demoLogin } from './actions'

export const metadata: Metadata = { title: '로그인' }

export default async function Login({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const groups = demoGroups()
  const failed = (await searchParams).error === 'account'
  return (
    <main className="login">
      <h1>대학 성과 데이터 플랫폼</h1>
      <p className="lead">학사, LMS, 취업, 산학협력 데이터를 매일 모아 검증하고 성과를 집계합니다.</p>
      <p className="notice">대학, 학생, 취업 정보는 모두 프로그램으로 만든 가상 데이터입니다. 공식 통계가 아닙니다.</p>
      {failed && (
        <p className="alert" role="alert">
          이 계정으로 로그인하지 못했습니다. 계정이 없거나 사용이 중지됐습니다.
        </p>
      )}
      {groups.length ? (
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
      ) : (
        <p className="alert">체험 로그인이 꺼져 있습니다.</p>
      )}
    </main>
  )
}
