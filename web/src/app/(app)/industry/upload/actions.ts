'use server'

import { redirect } from 'next/navigation'
import { tryCurrentUser } from '@/lib/current'
import { TABLES } from '@/lib/operations'
import type { Result } from '@/lib/result'
import { inbox, submit } from '@/lib/upload'

const wrong = (message: string): Result => ({ ok: false, message })

/** 산학협력 실적 엑셀을 받는다. 어느 대학의 파일인지는 로그인한 계정으로만 정한다 */
export async function submitIndustry(_: Result, form: FormData): Promise<Result> {
  const found = await tryCurrentUser(async (db, user) =>
    user.role === 'PROJECT_STAFF' ? ((await db.query('select code from svc.university where university_id = svc.ctx_university()')).rows[0]?.code as string | undefined) : undefined,
  )
  if (!found) redirect('/login')
  if (!found.value) return wrong('사업단 담당자만 올릴 수 있습니다.')
  const folder = inbox()
  if (!folder) return wrong('이 주소에서는 파일을 받지 않습니다.')
  const file = form.get('file')
  if (!(file instanceof File) || !file.size) return wrong('올릴 파일을 고르세요.')
  const result = await submit(file, found.value, folder)
  if ('rejected' in result) return wrong(`거부했습니다: ${result.rejected}. 먼저 받은 파일은 그대로입니다.`)
  const rows = Object.entries(result.rows).map(([name, n]) => `${TABLES[name]} ${n.toLocaleString('ko-KR')}행`)
  return { ok: true, message: `형식을 확인하고 받았습니다: ${rows.join(', ')}. 행의 검사와 반영은 다음 수집에서 합니다.` }
}
