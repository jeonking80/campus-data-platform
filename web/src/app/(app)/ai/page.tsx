import type { Metadata } from 'next'
import { Ask } from '@/components/ask'
import { PageHead } from '@/components/page-head'
import { ReleaseStatus } from '@/components/release-status'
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
      <PageHead title={AI.name} lead="성과 지표와 규정을 말하듯 묻고, 근거와 함께 답을 받습니다." />
      <ReleaseStatus release={status} />
      {!llmReady() && <p className="alert">이 주소에는 AI가 연결되어 있지 않습니다. 물으면 미리 준비한 예시 답변을 보여줍니다. 예시의 숫자는 이 대학의 실적이 아닙니다.</p>}
      <Ask examples={EXAMPLES.map((e) => e.question)} />
      <section className="section-card" aria-labelledby="how">
        <h2 id="how">답을 만드는 방법</h2>
        <dl className="terms">
          <dt>조회 범위</dt>
          <dd>로그인한 계정으로 볼 수 있는 집계와 규정만 조회합니다. 학생 개인의 정보와 다른 대학의 자료는 조회하지 않습니다.</dd>
          <dt>숫자</dt>
          <dd>AI가 계산하지 않고 조회한 값을 옮깁니다. 조회 결과에 없는 숫자가 답에 있으면 경고를 표시합니다.</dd>
          <dt>보내는 곳</dt>
          <dd>질문과 조회한 집계는 외부의 AI 서비스로 보내집니다. 학생의 이름이나 학번을 적지 마세요.</dd>
          <dt>음성</dt>
          <dd>말로 묻기와 답변 듣기는 브라우저에 들어 있는 기능을 씁니다. 말소리와 읽을 답변이 브라우저를 만든 회사의 서버로 보내질 수 있습니다. 이 플랫폼은 말소리를 받거나 저장하지 않습니다.</dd>
          <dt>대화</dt>
          <dd>질문마다 따로 답합니다. 앞의 질문을 이어서 묻지 못하고, 화면을 떠나면 답이 사라집니다.</dd>
        </dl>
      </section>
    </>
  )
}
