import Link from 'next/link'

export default function NotFound() {
  return (
    <main className="mx-auto grid max-w-xl justify-items-center gap-4 px-5 pt-[22vh] pb-12 text-center">
      <h1>없는 주소입니다</h1>
      <Link className="button primary" href="/dashboard">
        통합 대시보드로 가기
      </Link>
    </main>
  )
}
