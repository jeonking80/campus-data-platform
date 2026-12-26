import type { NextRequest } from 'next/server'
import { tryCurrentUser } from '@/lib/current'
import { release } from '@/lib/dashboard'
import { overLimit } from '@/lib/db'
import { screens, STUDENTS } from '@/lib/roles'
import { address, cleanSearch } from '@/lib/search'
import { cells, COLUMNS, list, recordDownload } from '@/lib/students'
import { xlsx } from '@/lib/xlsx'

/** 목록에 보이는 것과 같은 행과 열을 모든 쪽에 걸쳐 내려받는다. 조건은 쿠키가 아니라 누른 화면의 것을 쓴다. 받은 학생을 모두 열람 기록에 남긴다 */
export async function POST(request: NextRequest) {
  const origin = request.headers.get('origin')
  const host = request.headers.get('x-forwarded-host') ?? request.headers.get('host') // 프록시가 앞에 있으면 브라우저가 연 주소는 앞의 것이다
  if (!origin || !URL.canParse(origin) || new URL(origin).host !== host) return new Response(null, { status: 403 })
  const form = await request.formData().catch(() => new FormData())
  const text = (name: string) => cleanSearch(form.get(name))
  const filter = { q: text('q'), department: text('department'), status: text('status') }
  const found = await tryCurrentUser(async (db, user) => {
    if (!screens(user.role).includes(STUDENTS)) return null
    await recordDownload(db, filter) // 읽기 전에 남긴다. 한도를 넘은 요청은 여기서 끝나 목록을 DB에서 가져오지 않는다
    return { rows: await list(db, filter), day: (await release(db))?.asOf ?? null }
  }, 'log').catch((error) => {
    if (!overLimit(error)) throw error
    return 'limited' as const
  })
  if (found === 'limited') return new Response(null, { status: 303, headers: { location: address(STUDENTS.href, { department: filter.department, status: filter.status, limited: 1 }) } })
  if (!found) return new Response(null, { status: 303, headers: { location: '/login' } })
  if (!found.value) return new Response(null, { status: 404 })
  return new Response(new Uint8Array(xlsx('학생 목록', [COLUMNS, ...found.value.rows.map(cells)])), {
    headers: {
      'content-type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      'content-disposition': `attachment; filename="${['students', found.value.day].filter(Boolean).join('-')}.xlsx"`,
      'cache-control': 'private, no-store',
    },
  })
}
