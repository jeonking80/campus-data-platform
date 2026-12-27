import type { Metadata } from 'next'
import { Ask } from '@/components/ask'
import { PageHead } from '@/components/page-head'
import { EXAMPLES } from '@/lib/ai/examples'
import { llmReady } from '@/lib/ai/llm'
import { asCurrentUser } from '@/lib/current'
import { release } from '@/lib/dashboard'
import { AI, screens } from '@/lib/roles'

export const metadata: Metadata = { title: AI.name }
export const maxDuration = 60

export default async function Analysis() {
  const status = await asCurrentUser(async (db, user) => (screens(user.role).includes(AI) ? release(db) : null))
  if (!status)
    return (
      <>
        <h1>{AI.name}</h1>
        <p className="empty">이 화면은 교수와 대학의 담당자만 볼 수 있습니다.</p>
      </>
    )
  return (
    <>
      <PageHead title={AI.name} release={status} />
      <Ask examples={EXAMPLES.map((e) => e.question)}>{!llmReady() && <p className="alert">이 주소에는 AI가 연결되어 있지 않습니다. 물으면 미리 준비한 예시 답변을 보여줍니다. 예시의 숫자는 이 대학의 실적이 아닙니다.</p>}</Ask>
    </>
  )
}
