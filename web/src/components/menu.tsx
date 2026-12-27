'use client'

import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { Icon, type IconName } from './icons'

const ICONS: Record<string, IconName> = { '/dashboard': 'dashboard', '/industry': 'industry', '/operations': 'operations', '/students': 'students', '/ai': 'ai', '/admin': 'admin' }

export function Menu({ screens }: { screens: { href: string; name: string }[] }) {
  const path = usePathname()
  // 미리 읽기를 켜면 누르지 않은 '내 정보'가 열람으로 기록될 수 있다
  return (
    <nav aria-label="주 메뉴">
      {screens.map(({ href, name }) => (
        <Link key={href} href={href} prefetch={false} aria-current={path === href || path.startsWith(`${href}/`) ? 'page' : undefined}>
          <Icon name={ICONS[href] ?? 'user'} />
          {name}
        </Link>
      ))}
    </nav>
  )
}
