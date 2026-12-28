'use client'

import { Database, GraduationCap, Handshake, LayoutDashboard, type LucideIcon, Settings, Sparkles, UserRound } from 'lucide-react'
import Link from 'next/link'
import { usePathname } from 'next/navigation'

const ICONS: Record<string, LucideIcon> = { '/dashboard': LayoutDashboard, '/industry': Handshake, '/operations': Database, '/students': GraduationCap, '/ai': Sparkles, '/admin': Settings }

/** 넓은 화면에서는 왼쪽 가장자리, 좁은 화면에서는 엄지가 닿는 아래쪽에 둔다 */
export function Menu({ screens }: { screens: { href: string; name: string }[] }) {
  const path = usePathname()
  // 미리 읽기를 켜면 누르지 않은 '내 정보'가 열람으로 기록될 수 있다
  return (
    <nav aria-label="주 메뉴" className="fixed inset-x-0 bottom-0 z-40 flex border-t border-line bg-surface pb-[env(safe-area-inset-bottom)] lg:static lg:flex-col lg:gap-1 lg:border-0 lg:p-2">
      {screens.map(({ href, name }) => {
        const Icon = ICONS[href] ?? UserRound
        return (
          <Link
            key={href}
            href={href}
            prefetch={false}
            aria-current={path === href || path.startsWith(`${href}/`) ? 'page' : undefined}
            className="flex min-w-0 flex-1 flex-col items-center gap-1 px-1 py-2 text-center text-[11px] leading-tight font-medium text-muted transition-colors hover:text-ink aria-[current]:font-semibold aria-[current]:text-link lg:flex-none lg:rounded-[10px] lg:px-0 lg:py-2.5 lg:hover:bg-sunken lg:aria-[current]:bg-brand-soft"
          >
            <Icon size={20} strokeWidth={1.8} aria-hidden="true" />
            {name}
          </Link>
        )
      })}
    </nav>
  )
}
