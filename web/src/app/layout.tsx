import type { Metadata, Viewport } from 'next'
import type { ReactNode } from 'react'
import './globals.css'

export const metadata: Metadata = {
  title: { default: '대학 성과 데이터 플랫폼', template: '%s · 대학 성과 데이터 플랫폼' },
  description: '대학의 교육, 취업, 산학협력 성과를 매일 집계합니다. 모든 데이터는 가상입니다.',
  robots: { index: false },
}

export const viewport: Viewport = { width: 'device-width', initialScale: 1, colorScheme: 'light dark' }

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <html lang="ko">
      <body>{children}</body>
    </html>
  )
}
