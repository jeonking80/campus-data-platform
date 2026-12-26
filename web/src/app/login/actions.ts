'use server'

import { cookies } from 'next/headers'
import { redirect } from 'next/navigation'
import { endSession } from '@/lib/db'
import { demoAccount } from '@/lib/demo'
import { forgetSearches } from '@/lib/search'
import { COOKIE } from '@/lib/session'
import { farewell } from '@/lib/sso'
import { signIn } from './sign-in'

/** 체험 로그인. 정해 둔 계정만 받으며, 로그인한 뒤에는 실제 로그인과 같은 세션과 권한을 거친다 */
export async function demoLogin(form: FormData) {
  const account = demoAccount(form.get('account'))
  if (!account || !(await signIn(account.issuer, account.subject))) redirect('/login?error=account')
  redirect('/dashboard')
}

/** 이 서비스의 세션을 끝내고, SSO로 로그인했으면 로그인 서버에서도 로그아웃하게 보낸다 */
export async function logout() {
  const jar = await cookies()
  const token = jar.get(COOKIE)?.value
  const issuer = token ? await endSession(token) : null
  jar.delete(COOKIE)
  await forgetSearches()
  redirect((issuer && (await farewell(issuer))) || '/login')
}
