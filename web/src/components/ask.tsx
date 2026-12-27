'use client'

import { useState, useTransition } from 'react'
import { askAi } from '@/app/(app)/ai/actions'
import { NUMBERS, Table } from '@/components/table'
import type { Answer } from '@/lib/ai/ask'

const REASONS = {
  NO_KEY: '이 주소에는 AI가 연결되어 있지 않아',
  DAILY_LIMIT: '오늘 물을 수 있는 횟수를 모두 써서',
  BUSY: 'AI 서비스의 무료 한도를 넘어',
  TIMEOUT: 'AI 서비스의 답이 늦어',
  FAILED: 'AI 서비스가 답하지 않아',
}

export function Ask({ examples }: { examples: string[] }) {
  const [question, setQuestion] = useState('')
  const [answers, setAnswers] = useState<Answer[]>([])
  const [wrong, setWrong] = useState('')
  const [pending, start] = useTransition()
  const send = () =>
    start(async () => {
      setWrong('')
      const asked = await askAi(question).catch(() => ({ wrong: '답을 받지 못했습니다. 잠시 뒤 다시 물어보세요.' }))
      if ('wrong' in asked) return setWrong(asked.wrong)
      setAnswers((before) => [asked.answer, ...before])
      setQuestion('')
    })
  return (
    <>
      <section aria-labelledby="ask">
        <h2 id="ask">질문하기</h2>
        <form
          className="ask"
          aria-label="AI에 질문하기"
          onSubmit={(e) => {
            e.preventDefault()
            send()
          }}
        >
          <div>
            <label htmlFor="question">질문</label>
            <textarea id="question" value={question} onChange={(e) => setQuestion(e.target.value)} rows={2} maxLength={300} readOnly={pending} />
          </div>
          <button className="button" type="submit" disabled={pending}>
            묻기
          </button>
        </form>
        <p className={wrong ? 'result bad' : 'result'} role="status">
          {pending ? '조회하고 답을 만드는 중입니다.' : wrong || (answers.length > 0 && '답이 아래에 있습니다.')}
        </p>
        <ul className="chips" aria-label="질문의 예">
          {examples.map((e) => (
            <li key={e}>
              <button className="button" type="button" disabled={pending} onClick={() => setQuestion(e)}>
                {e}
              </button>
            </li>
          ))}
        </ul>
      </section>
      {answers.map((a, i) => (
        <Reply key={answers.length - i} answer={a} />
      ))}
    </>
  )
}

function Reply({ answer: a }: { answer: Answer }) {
  return (
    <article className="card reply" aria-label="답변">
      <h2>
        {a.question}
        {a.example && <span className="tag">예시 답변</span>}
      </h2>
      {a.example && (
        <p className="alert">
          {REASONS[a.example.reason]} 미리 준비한 예시 답변을 보여줍니다. AI가 만든 답이 아니며, 숫자는 이 대학의 실적이 아닙니다.
          <br />
          예시 질문: {a.example.question}
        </p>
      )}
      {a.unsupported.length > 0 && (
        <p className="alert" role="alert">
          조회 결과에 없는 숫자가 답에 있습니다: {a.unsupported.join(', ')}. 이 숫자는 믿지 말고 아래의 조회한 자료를 확인하세요.
        </p>
      )}
      <p className="said">{a.text}</p>
      <h3>근거</h3>
      {a.evidence.length ? (
        <ul>
          {a.evidence.map((e) => (
            <li key={`${e.name} ${e.detail}`}>
              {e.name} ({e.detail})
            </li>
          ))}
        </ul>
      ) : (
        <p className="help">조회한 자료 없이 만든 답입니다.</p>
      )}
      {a.tools.length > 0 && (
        <details>
          <summary>사용한 도구와 조회한 자료</summary>
          {a.tools.map((t, i) => {
            const lines = t.lines.map(({ suppressed, ...l }) => (suppressed ? { ...l, ['비교' in l ? '차이' : t.lines.some((o) => o.실적) ? '실적' : '값']: '비공개' } : l) as Record<string, string>)
            const head = [...new Set(lines.flatMap((l) => Object.keys(l)))]
            return (
              <section key={i} aria-label={t.name}>
                <h3>{t.name}</h3>
                {t.note && <p className="help">{t.note}</p>}
                {lines.length > 0 && (
                  <Table name={t.name} head={head}>
                    {lines.map((l, j) => (
                      <tr key={j}>
                        {head.map((k) => (
                          <td key={k} className={k === '내용' ? 'passage' : NUMBERS.has(k) ? 'number' : undefined}>
                            {l[k] ?? '–'}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </Table>
                )}
              </section>
            )
          })}
        </details>
      )}
    </article>
  )
}
