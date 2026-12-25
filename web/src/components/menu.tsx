'use client'

import Link from 'next/link'
import { usePathname } from 'next/navigation'

export function Menu({ screens }: { screens: { href: string; name: string }[] }) {
  const path = usePathname()
  return (
    <nav aria-label="주 메뉴">
      {screens.map(({ href, name }) => (
        <Link key={href} href={href} aria-current={path === href ? 'page' : undefined}>
          {name}
        </Link>
      ))}
    </nav>
  )
}
