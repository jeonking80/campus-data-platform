import type { NextConfig } from 'next'

const headers = [
  // 다른 사이트의 화면 안에 넣어 누르게 하거나, 외부로 양식을 보내지 못하게 한다
  { key: 'Content-Security-Policy', value: "frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'" },
  { key: 'X-Content-Type-Options', value: 'nosniff' },
  { key: 'Referrer-Policy', value: 'same-origin' },
]

export default {
  poweredByHeader: false,
  // 컨테이너 이미지에는 실행에 필요한 파일만 담는다. Vercel과 next start는 이 방식을 쓰지 않는다
  output: process.env.STANDALONE ? 'standalone' : undefined,
  // next dev가 AI 에이전트용 지시문(AGENTS.md)을 만들지 않게 한다. 규칙은 저장소의 AGENTS.md만 따른다
  agentRules: false,
  // 실적 엑셀은 10MB까지 받는다. 넘는 파일은 파이프라인이 이유와 함께 거부하도록 조금 더 받는다
  experimental: { agentUpgrade: false, serverActions: { bodySizeLimit: '11mb' } },
  turbopack: { root: import.meta.dirname },
  headers: async () => [{ source: '/:path*', headers }],
} satisfies NextConfig
