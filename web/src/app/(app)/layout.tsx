import Link from 'next/link'
import type { ReactNode } from 'react'
import { asCurrentUser } from '@/lib/current'
import { release } from '@/lib/dashboard'
import { ROLES } from '@/lib/db'
import { logout } from '../login/actions'

export default async function AppLayout({ children }: { children: ReactNode }) {
  const { university, role } = await asCurrentUser(async (db, user) => ({ university: (await release(db))?.university, role: ROLES[user.role] }))
  return (
    <>
      <a className="skip" href="#content">
        본문으로 건너뛰기
      </a>
      <header className="top">
        <div className="wrap">
          <strong className="brand">대학 성과 데이터 플랫폼</strong>
          <nav aria-label="주 메뉴">
            <Link href="/dashboard" aria-current="page">
              통합 대시보드
            </Link>
          </nav>
          <form className="account" action={logout}>
            <span>
              {university} {role}
            </span>
            <button className="button" type="submit">
              로그아웃
            </button>
          </form>
        </div>
      </header>
      <main id="content" className="wrap">
        {children}
      </main>
      <footer className="wrap foot">모든 데이터는 프로그램으로 만든 가상 데이터이며 공식 통계가 아닙니다.</footer>
    </>
  )
}
