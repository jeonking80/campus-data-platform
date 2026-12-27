'use client'

import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { COMPANIES, INDUSTRY, UPLOAD } from '@/lib/roles'

/** 산학협력 성과 안의 화면을 고르는 줄. 지표의 근거는 성과 요약에 딸린 화면이다 */
export function IndustryNav() {
  const path = usePathname()
  const inside = [COMPANIES, UPLOAD].find((s) => s.href === path)?.href ?? INDUSTRY.href
  return (
    <nav className="subtabs" aria-label="산학협력 화면">
      {[{ ...INDUSTRY, name: '성과 요약' }, COMPANIES, UPLOAD].map((s) => (
        <Link key={s.href} href={s.href} prefetch={false} aria-current={s.href !== inside ? undefined : s.href === path ? 'page' : 'true'}>
          {s.name}
        </Link>
      ))}
    </nav>
  )
}
