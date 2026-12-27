'use client'

import { usePathname, useSearchParams } from 'next/navigation'
import { useEffect, useState } from 'react'

/** 다음 화면을 불러오는 동안 맨 위에 가는 줄을 보여준다. 화면은 새로 고치지 않고 바뀐 곳만 바꾼다 */
export function ProgressLine() {
  const at = `${usePathname()}?${useSearchParams()}`
  const [from, setFrom] = useState<string | null>(null)
  useEffect(() => {
    const click = (e: MouseEvent) => {
      const link = e.target instanceof Element ? e.target.closest('a') : null
      if (!link || e.metaKey || e.ctrlKey || e.shiftKey || link.origin !== location.origin || link.target || link.hash) return
      if (link.pathname + link.search !== location.pathname + location.search) setFrom(at)
    }
    document.addEventListener('click', click)
    return () => document.removeEventListener('click', click)
  }, [at])
  return from === at ? (
    <div className="loading-line fixed inset-x-0 top-0 z-50 h-0.5 overflow-hidden bg-brand-soft" aria-hidden="true">
      <div className="h-full w-1/3 animate-[slide_1s_ease-in-out_infinite] bg-brand" />
    </div>
  ) : null
}
