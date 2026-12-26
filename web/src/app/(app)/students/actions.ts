'use server'

import { cookies } from 'next/headers'
import { redirect } from 'next/navigation'
import { cookieOptions, HOURS } from '@/lib/session'
import { cleanSearch, SEARCH } from '@/lib/students'

/** 이름과 학번은 쿠키로, 개인정보가 아닌 조건은 주소로 보낸다 */
export async function search(form: FormData) {
  const jar = await cookies()
  const q = cleanSearch(form.get('q'))
  if (q) jar.set(SEARCH.name, q, cookieOptions(SEARCH.path, HOURS * 3600))
  else jar.delete(SEARCH)
  const chosen = ['department', 'status'].map((name) => [name, String(form.get(name) ?? '')]).filter(([, value]) => value)
  redirect(chosen.length ? `/students?${new URLSearchParams(chosen)}` : '/students')
}
