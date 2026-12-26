import { cookies } from 'next/headers'
import type { NextRequest } from 'next/server'
import { tryCurrentUser } from '@/lib/current'
import { release } from '@/lib/dashboard'
import { screens, STUDENTS } from '@/lib/roles'
import { cells, cleanSearch, COLUMNS, list, record, SEARCH } from '@/lib/students'
import { xlsx } from '@/lib/xlsx'

/** 목록에 보이는 것과 같은 행과 열을 모든 쪽에 걸쳐 내려받는다. 받은 학생을 모두 열람 기록에 남긴다 */
export async function POST(request: NextRequest) {
  const origin = request.headers.get('origin')
  if (!origin || !URL.canParse(origin) || new URL(origin).host !== request.headers.get('host')) return new Response(null, { status: 403 })
  const form = await request.formData().catch(() => new FormData())
  const text = (name: string) => cleanSearch(form.get(name))
  const filter = { q: cleanSearch((await cookies()).get(SEARCH.name)?.value), department: text('department'), status: text('status') }
  const found = await tryCurrentUser(async (db, user) => {
    if (!screens(user.role).includes(STUDENTS)) return null
    const rows = await list(db, filter)
    await record(db, 'STUDENT_DOWNLOAD', rows.map((r) => r.student_key))
    return { rows, day: (await release(db))?.asOf }
  }, true)
  if (!found) return new Response(null, { status: 303, headers: { location: '/login' } })
  if (!found.value) return new Response(null, { status: 404 })
  return new Response(new Uint8Array(xlsx('학생 목록', [COLUMNS, ...found.value.rows.map(cells)])), {
    headers: {
      'content-type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      'content-disposition': `attachment; filename="students-${found.value.day}.xlsx"`,
      'cache-control': 'private, no-store',
    },
  })
}
