import { ChevronLeft, ChevronRight } from 'lucide-react'
import Link from 'next/link'

/** at: 지금 몇 쪽인지. 전체 쪽수를 세지 않는 목록에서는 쪽 번호만 적는다 */
export function Pager({ before, after, at }: { before: string | false; after: string | false; at: string }) {
  if (!before && !after) return null
  return (
    <nav className="flex items-center justify-center gap-3" aria-label="쪽">
      {before && (
        <Link className="button small" href={before} prefetch={false}>
          <ChevronLeft size={15} aria-hidden="true" />
          이전
        </Link>
      )}
      <span className="text-[13px] text-muted tabular-nums">{at}</span>
      {after && (
        <Link className="button small" href={after} prefetch={false}>
          다음
          <ChevronRight size={15} aria-hidden="true" />
        </Link>
      )}
    </nav>
  )
}
