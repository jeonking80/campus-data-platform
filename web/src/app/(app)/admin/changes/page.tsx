import type { Metadata } from 'next'
import { ChangeTable } from '@/components/change-table'
import { Pager } from '@/components/pager'
import { TipRow } from '@/components/tip'
import { changes, PAGE, pageNumber } from '@/lib/admin'
import { CHANGES } from '@/lib/roles'
import { address } from '@/lib/search'
import { open } from '../open'

export const metadata: Metadata = { title: CHANGES.name }

export default async function Changes({ searchParams }: { searchParams: Promise<{ page?: string | string[] }> }) {
  const page = pageNumber((await searchParams).page)
  const rows = await open(CHANGES, (db) => changes(db, page))
  if (!rows) return null
  return (
    <>
      <section className="section-card" aria-label={CHANGES.name}>
        <div className="card-head">
          <TipRow id="changes" tip="대학, SSO 설정, 계정을 바꾸면 DB가 바꾼 것과 함께 남깁니다. 관리자도 고치거나 지울 수 없고, 3년 동안 보관합니다. '설치 작업'은 화면이 아니라 서버의 명령으로 바꾼 것입니다.">
            <h1>{CHANGES.name}</h1>
          </TipRow>
        </div>
        {rows.length === 0 ? <p className="empty">남아 있는 이력이 없습니다.</p> : <ChangeTable name={CHANGES.name} rows={rows.slice(0, PAGE)} />}
      </section>
      <Pager before={page > 1 && address(CHANGES.href, { page: page - 1 })} after={rows.length > PAGE && address(CHANGES.href, { page: page + 1 })} at={`${page}쪽`} />
    </>
  )
}
