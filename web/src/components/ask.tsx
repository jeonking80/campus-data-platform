'use client'

import { useState, useTransition } from 'react'
import { askAi } from '@/app/(app)/ai/actions'
import { NUMBERS, Table } from '@/components/table'
import type { Answer } from '@/lib/ai/ask'
import { spoken } from '@/lib/ai/numbers'
import { type Listening, useListen, useSpeak } from '@/lib/voice'

const REASONS = {
  NO_KEY: '이 주소에는 AI가 연결되어 있지 않아',
  DAILY_LIMIT: '오늘 물을 수 있는 횟수를 모두 써서',
  BUSY: 'AI 서비스의 무료 한도를 넘어',
  TIMEOUT: 'AI 서비스의 답이 늦어',
  FAILED: 'AI 서비스가 답하지 않아',
}

const VOICE: { [state in Listening]: string } = {
  off: '',
  starting: '마이크를 준비하고 있습니다. 브라우저가 물으면 마이크 사용을 허용하세요.',
  listening: '듣고 있습니다. 말을 마치면 문장을 적습니다.',
  closing: '알아들은 문장을 적고 있습니다.',
}

/** 답변을 읽는 글. 예시 답변과 경고는 화면을 보지 않아도 알 수 있게 먼저 읽는다 */
const script = (a: Answer) => [
  ...(a.example ? ['미리 준비한 예시 답변입니다. 숫자는 이 대학의 실적이 아닙니다.'] : []),
  ...(a.unsupported.length ? ['주의하세요. 조회 결과에 없는 숫자가 답에 있습니다. 화면을 확인하세요.'] : []),
  ...spoken(a.text),
]

export function Ask({ examples }: { examples: string[] }) {
  const [question, setQuestion] = useState('')
  const [answers, setAnswers] = useState<Answer[]>([])
  const [wrong, setWrong] = useState('')
  const [notice, setNotice] = useState<'unread' | 'open' | 'read'>('unread')
  const [heard, setHeard] = useState(false)
  const [pending, start] = useTransition()
  const speaker = useSpeak()
  // 알아들은 문장은 질문 칸에 적기만 한다. 보내는 것은 사람이 '묻기'를 누를 때뿐이다
  const voice = useListen(setQuestion, (problem) => (problem ? setWrong(problem) : setHeard(true)))
  const busy = pending || voice.state !== 'off'
  const listen = () => {
    setNotice('read')
    setWrong('')
    setHeard(false)
    speaker.stop() // 읽는 소리를 질문으로 알아듣지 않게 한다
    voice.start()
  }
  const send = () =>
    start(async () => {
      setWrong('')
      setHeard(false)
      const asked = await askAi(question).catch(() => ({ wrong: '답을 받지 못했습니다. 잠시 뒤 다시 물어보세요.' }))
      if ('wrong' in asked) return setWrong(asked.wrong)
      setAnswers((before) => [asked.answer, ...before])
      setQuestion('')
    })
  return (
    <>
      <section className="panel" aria-labelledby="ask">
        <h2 id="ask">질문하기</h2>
        <form
          className="ask"
          aria-label="AI에 질문하기"
          onSubmit={(e) => {
            e.preventDefault()
            if (!busy) send()
          }}
        >
          <div>
            <label htmlFor="question">질문</label>
            <textarea id="question" value={question} onChange={(e) => setQuestion(e.target.value)} rows={2} maxLength={300} readOnly={busy} />
          </div>
          {voice.supported && (
            <button className="button" type="button" disabled={pending || notice === 'open'} onClick={() => (voice.state !== 'off' ? voice.stop() : notice === 'read' ? listen() : setNotice('open'))}>
              {voice.state === 'off' ? '말로 묻기' : voice.state === 'listening' ? '그만 말하기' : '취소'}
            </button>
          )}
          <button className="button primary" type="submit" disabled={busy}>
            묻기
          </button>
        </form>
        {voice.supported === false && <p className="help">이 브라우저에서는 말로 물을 수 없습니다. 같은 질문을 글로 물을 수 있습니다.</p>}
        {notice === 'open' && (
          <div className="card" role="group" aria-label="말로 묻기 전에">
            <p>
              브라우저에 들어 있는 음성 인식을 씁니다. <strong>말소리가 브라우저를 만든 회사의 서버로 보내질 수 있습니다.</strong> 이 플랫폼은 말소리를 받거나 저장하지 않습니다. 학생의 이름이나 학번을 말하지 마세요.
            </p>
            <div className="chips">
              <button className="button primary" type="button" autoFocus onClick={listen}>
                말하기 시작
              </button>
              <button className="button" type="button" onClick={() => setNotice('unread')}>
                그만두기
              </button>
            </div>
          </div>
        )}
        <p className={wrong ? 'result bad' : 'result'} role="status">
          {pending ? '조회하고 답을 만드는 중입니다.' : VOICE[voice.state] || wrong || (heard ? "알아들은 문장을 확인하고, 틀린 곳을 고친 뒤 '묻기'를 누르세요." : answers.length > 0 && '답이 아래에 있습니다.')}
        </p>
        <ul className="chips" aria-label="질문의 예">
          {examples.map((e) => (
            <li key={e}>
              <button className="button" type="button" disabled={busy} onClick={() => setQuestion(e)}>
                {e}
              </button>
            </li>
          ))}
        </ul>
      </section>
      {answers.map((a, i) => (
        <Reply key={answers.length - i} id={answers.length - i} answer={a} speaker={speaker} />
      ))}
    </>
  )
}

function Reply({ id, answer: a, speaker }: { id: number; answer: Answer; speaker: ReturnType<typeof useSpeak> }) {
  const reading = speaker.reading === id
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
      {speaker.supported && (
        <div>
          <button className="button" type="button" onClick={() => (reading ? speaker.stop() : speaker.read(id, script(a)))}>
            {reading ? '그만 듣기' : '답변 듣기'}
          </button>
          {speaker.problem?.id === id && (
            <p className="help" role="alert">
              {speaker.problem.text}
            </p>
          )}
        </div>
      )}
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
