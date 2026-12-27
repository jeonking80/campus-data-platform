import type { Metadata } from 'next'
import { ChangeTable } from '@/components/change-table'
import { PageHead } from '@/components/page-head'
import { Pager } from '@/components/pager'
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
      <PageHead title={CHANGES.name} lead="대학, 로그인 서버, 계정을 누가 어떻게 바꿨는지 확인합니다." />
      <section className="section-card" aria-label={CHANGES.name}>
        {rows.length === 0 ? <p className="empty">남아 있는 이력이 없습니다.</p> : <ChangeTable name={CHANGES.name} rows={rows.slice(0, PAGE)} />}
        <Pager before={page > 1 && address(CHANGES.href, { page: page - 1 })} after={rows.length > PAGE && address(CHANGES.href, { page: page + 1 })} />
        <p className="help">대학, SSO 설정, 계정을 바꾸면 DB가 바꾼 것과 함께 남깁니다. 관리자도 고치거나 지울 수 없고, 3년 동안 보관합니다. &lsquo;설치 작업&rsquo;은 화면이 아니라 서버의 명령으로 바꾼 것입니다.</p>
      </section>
    </>
  )
}
