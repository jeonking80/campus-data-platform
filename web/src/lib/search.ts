import { cookies } from 'next/headers'
import { cookieOptions, HOURS } from './session'

/** 찾는 이름과 번호. 주소에 넣으면 서버의 접속 기록과 방문 기록에 남으므로 화면마다 쿠키로 주고받는다 */
export const STUDENT_SEARCH = { name: 'student-search', path: '/students' }
export const ACCOUNT_SEARCH = { name: 'account-search', path: '/admin/accounts' }

/** 50자까지. 두 칸을 쓰는 글자(이모지 등)의 가운데를 자르면 쿠키에 담을 수 없으므로 글자 단위로 자른다 */
export const cleanSearch = (text: unknown) => (typeof text === 'string' ? [...text.toWellFormed().normalize('NFC').replace(/\p{Cc}/gu, '').trim()].slice(0, 50).join('') : '')

export const searched = async (cookie: { name: string }) => cleanSearch((await cookies()).get(cookie.name)?.value)

/** 찾는 말은 쿠키에 두고, 개인정보가 아닌 조건(names)만 넣은 주소를 돌려준다 */
export async function remember(form: FormData, cookie: { name: string; path: string }, names: string[]): Promise<string> {
  const jar = await cookies()
  const q = cleanSearch(form.get('q'))
  if (q) jar.set(cookie.name, q, cookieOptions(cookie.path, HOURS * 3600))
  else jar.delete(cookie)
  return address(cookie.path, Object.fromEntries(names.map((name) => [name, String(form.get(name) ?? '')])))
}

/** 비어 있는 조건을 뺀 주소 */
export function address(path: string, conditions: Record<string, string | number>): string {
  const chosen = Object.entries(conditions).filter(([, value]) => value !== '').map(([name, value]) => [name, String(value)])
  return chosen.length ? `${path}?${new URLSearchParams(chosen)}` : path
}

/** 이 컴퓨터를 함께 쓰는 앞사람이 찾던 말을 지운다 */
export async function forgetSearches() {
  const jar = await cookies()
  for (const cookie of [STUDENT_SEARCH, ACCOUNT_SEARCH]) jar.delete(cookie)
}
