'use client'

import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { COMPANIES, INDUSTRY, UPLOAD } from '@/lib/roles'

/** 산학협력 성과 안의 화면을 고르는 줄 */
export function IndustryNav() {
  const path = usePathname()
  return (
    <nav className="subtabs" aria-label="산학협력 화면">
      {[SUMMARY, COMPANIES, UPLOAD].map((s) => (
        <Link key={s.href} href={s.href} prefetch={false} aria-current={s.href === path ? 'page' : undefined}>
          {s.name}
        </Link>
      ))}
    </nav>
  )
}

const SUMMARY = { ...INDUSTRY, name: '성과 요약' }
