'use client'

import Link from 'next/link'
import { usePathname } from 'next/navigation'
import type { Screen } from '@/lib/roles'

/** 화면 안의 화면을 고르는 줄 */
export function Tabs({ name, screens }: { name: string; screens: Screen[] }) {
  const path = usePathname()
  return (
    <nav className="subtabs" aria-label={name}>
      {screens.map((s) => (
        <Link key={s.href} href={s.href} prefetch={false} aria-current={path === s.href || path.startsWith(`${s.href}/`) ? 'page' : undefined}>
          {s.name}
        </Link>
      ))}
    </nav>
  )
}
