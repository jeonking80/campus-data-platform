'use server'

import { cookies } from 'next/headers'
import { redirect } from 'next/navigation'
import { asUser } from '@/lib/db'
import { demoAccount } from '@/lib/demo'
import { COOKIE, HOURS, seal } from '@/lib/session'

/** 체험 로그인. 정해 둔 계정만 받으며, 로그인한 뒤에는 실제 로그인과 같은 세션과 권한을 거친다 */
export async function demoLogin(form: FormData) {
  const account = demoAccount(form.get('account'))
  if (!account || !(await asUser(account, async () => true))) redirect('/login?error=account')
  ;(await cookies()).set(COOKIE, seal({ issuer: account.issuer, subject: account.subject }), { httpOnly: true, sameSite: 'lax', secure: process.env.NODE_ENV === 'production', path: '/', maxAge: HOURS * 3600 })
  redirect('/dashboard')
}

export async function logout() {
  ;(await cookies()).delete(COOKIE)
  redirect('/login')
}
