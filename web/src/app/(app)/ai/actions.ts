'use server'

import { redirect } from 'next/navigation'
import { type Answer, ask, type Run } from '@/lib/ai/ask'
import { tryCurrentUser } from '@/lib/current'
import { AI, screens } from '@/lib/roles'

export type Asked = { answer: Answer } | { wrong: string }

const LENGTH = 300
// LLM은 바깥의 서비스다. 사람을 가리키는 번호와 주소는 보내지 않는다
// 차례로 숫자만 이어진 학번, 영문자로 시작하는 학번(N22-01234), 주민등록번호, 전화번호, 이메일
const PERSONAL = /\d{8,}|[a-z]\d{2}[-. ]?\d{5}|\d{6}[-. ]\d{7}|(?<!\d)0\d{1,2}[-. ]\d{3,4}[-. ]\d{4}|\S@\S/i

/** AI에 묻는다. 대학과 역할은 로그인한 계정으로만 정한다 */
export async function askAi(question: unknown): Promise<Asked> {
  const allowed = await tryCurrentUser(async (_, user) => screens(user.role).includes(AI))
  if (!allowed) redirect('/login')
  if (!allowed.value) return { wrong: '이 화면을 쓸 수 없는 계정입니다.' }
  const text = typeof question === 'string' ? question.trim() : ''
  if (!text) return { wrong: '질문을 적으세요.' }
  if (text.length > LENGTH) return { wrong: `질문은 ${LENGTH}자까지 적을 수 있습니다.` }
  if (PERSONAL.test(text.normalize('NFKC'))) return { wrong: '학번, 주민등록번호, 전화번호, 이메일은 보내지 않습니다. 빼고 다시 물어보세요.' }
  const run: Run = (work, mode) => tryCurrentUser(work, mode)
  const answer = await ask(text, run)
  if (!answer) redirect('/login')
  return { answer }
}
