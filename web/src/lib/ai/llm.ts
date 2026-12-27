/** OpenAI와 같은 형식의 LLM 한 곳. 주소, 모델, 키는 환경 변수로 바꾼다 */
type Call = { id: string; type: 'function'; function: { name: string; arguments: string } }
export type Message = { role: 'system' | 'user' | 'tool' | 'assistant'; content: string | null; tool_calls?: Call[]; tool_call_id?: string }

export type Reason = 'NO_KEY' | 'DAILY_LIMIT' | 'BUSY' | 'TIMEOUT' | 'FAILED'

/** 답을 만들지 못한 이유. 화면은 예시 답변으로 바꾼다 */
export class NoAnswer extends Error {
  constructor(readonly reason: Reason) {
    super(reason)
  }
}

const number = (text: string | undefined, fallback: number) => (Number(text) > 0 ? Number(text) : fallback)

export const llmReady = () => !!process.env.LLM_API_KEY
/** 질문 하나에 쓰는 시간. 여러 번 주고받는 것을 모두 더한 것 */
export const deadline = () => AbortSignal.timeout(number(process.env.LLM_TIMEOUT_MS, 30_000))

export async function complete(messages: Message[], tools: object[] | null, signal: AbortSignal): Promise<Message> {
  const url = process.env.LLM_BASE_URL || 'https://integrate.api.nvidia.com/v1'
  const model = process.env.LLM_MODEL || 'nvidia/nemotron-3.5-super-vl-120b-a12b'
  let answer: Response, found: { choices?: { message?: Message }[] }
  try {
    answer = await fetch(`${url}/chat/completions`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${process.env.LLM_API_KEY}` },
      body: JSON.stringify({ model, messages, ...(tools && { tools }), temperature: 0, max_tokens: 1500 }),
      signal,
      redirect: 'error',
    })
    found = answer.ok ? await answer.json() : {}
  } catch {
    throw new NoAnswer(signal.aborted ? 'TIMEOUT' : 'FAILED')
  }
  const message = found.choices?.[0]?.message
  if (!message) {
    // 받은 글에는 보낸 질문이 들어 있을 수 있어 기록하지 않는다
    console.error(`LLM이 답하지 않음 (HTTP ${answer.status})`)
    throw new NoAnswer(answer.status === 429 ? 'BUSY' : 'FAILED')
  }
  return { role: 'assistant', content: message.content ?? null, ...(message.tool_calls?.length && { tool_calls: message.tool_calls }) }
}
