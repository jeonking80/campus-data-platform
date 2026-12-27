import { LogOut } from 'lucide-react'
import { type ReactNode, Suspense } from 'react'
import { Emblem } from '@/components/icons'
import { Menu } from '@/components/menu'
import { ProgressLine } from '@/components/progress-line'
import { Tips } from '@/components/tips'
import { asCurrentUser } from '@/lib/current'
import { release } from '@/lib/dashboard'
import { ROLES, screens } from '@/lib/roles'
import { logout } from '../login/actions'

export default async function AppLayout({ children }: { children: ReactNode }) {
  const { university, role } = await asCurrentUser(async (db, user) => ({ university: (await release(db))?.university, role: user.role }))
  return (
    <div className="min-h-dvh lg:pl-[84px]">
      <Suspense>
        <ProgressLine />
      </Suspense>
      <a className="skip" href="#content">
        본문으로 건너뛰기
      </a>
      <header>
        <div className="border-line bg-surface lg:fixed lg:inset-y-0 lg:left-0 lg:z-30 lg:w-[84px] lg:overflow-y-auto lg:border-r">
          <div className="hidden h-[52px] place-items-center lg:grid">
            <Emblem size={30} />
          </div>
          <Menu screens={screens(role)} />
        </div>
        <div className="flex h-[52px] items-center justify-between gap-3 border-b border-line bg-surface px-4 lg:px-6">
          <div className="flex min-w-0 items-center gap-2.5">
            <span className="lg:hidden">
              <Emblem size={26} />
            </span>
            <strong className="truncate">{university ?? '플랫폼 운영'}</strong>
            <span className="hidden border-l border-line pl-2.5 text-[13px] text-muted sm:inline">대학 성과 데이터 플랫폼</span>
          </div>
          <form className="account flex flex-none items-center gap-1.5" action={logout}>
            <p className="text-[13px] font-medium">
              <span className="sr-only">{university}</span> {ROLES[role]}
            </p>
            <button className="button ghost small" type="submit">
              <LogOut size={15} aria-hidden="true" />
              로그아웃
            </button>
          </form>
        </div>
      </header>
      <main id="content" className="mx-auto grid max-w-[1440px] grid-cols-[minmax(0,1fr)] gap-3.5 px-4 pt-4 pb-6 lg:px-6">
        {children}
      </main>
      <footer className="px-4 pb-24 text-center text-xs text-muted lg:pb-6">모든 데이터는 프로그램으로 만든 가상 데이터이며 공식 통계가 아닙니다.</footer>
      <Tips />
    </div>
  )
}
