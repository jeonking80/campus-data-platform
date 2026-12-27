import type { ReactNode } from 'react'
import { Emblem, Icon } from '@/components/icons'
import { Menu } from '@/components/menu'
import { asCurrentUser } from '@/lib/current'
import { release } from '@/lib/dashboard'
import { ROLES, screens } from '@/lib/roles'
import { logout } from '../login/actions'

export default async function AppLayout({ children }: { children: ReactNode }) {
  const { university, role } = await asCurrentUser(async (db, user) => ({ university: (await release(db))?.university, role: user.role }))
  return (
    <div className="shell">
      <a className="skip" href="#content">
        본문으로 건너뛰기
      </a>
      <header className="top">
        <div className="brand">
          <Emblem />
          <div>
            <strong>{university ?? '플랫폼 운영'}</strong>
            <span>대학 성과 데이터 플랫폼</span>
          </div>
        </div>
        <Menu screens={screens(role)} />
        <form className="account" action={logout}>
          <span className="avatar">
            <Icon name="user" />
          </span>
          <p title={[university, ROLES[role]].filter(Boolean).join(' ')}>
            <span>{university}</span> <strong>{ROLES[role]}</strong>
          </p>
          <button className="button" type="submit">
            <Icon name="logout" />
            로그아웃
          </button>
        </form>
      </header>
      <div className="workspace">
        <main id="content">{children}</main>
        <footer className="foot">모든 데이터는 프로그램으로 만든 가상 데이터이며 공식 통계가 아닙니다.</footer>
      </div>
    </div>
  )
}
