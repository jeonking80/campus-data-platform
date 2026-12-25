import Link from 'next/link'

export default function NotFound() {
  return (
    <main className="plain">
      <h1>없는 주소입니다</h1>
      <p>
        <Link href="/dashboard">통합 대시보드로 가기</Link>
      </p>
    </main>
  )
}
