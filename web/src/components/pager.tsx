import Link from 'next/link'

export function Pager({ before, after }: { before: string | false; after: string | false }) {
  if (!before && !after) return null
  return (
    <nav className="years pages" aria-label="쪽">
      {before && (
        <Link href={before} prefetch={false}>
          이전
        </Link>
      )}
      {after && (
        <Link href={after} prefetch={false}>
          다음
        </Link>
      )}
    </nav>
  )
}
