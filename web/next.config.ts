import type { NextConfig } from 'next'

const headers = [
  // 다른 사이트의 화면 안에 넣어 누르게 하거나, 외부로 양식을 보내지 못하게 한다
  { key: 'Content-Security-Policy', value: "frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'" },
  { key: 'X-Content-Type-Options', value: 'nosniff' },
  { key: 'Referrer-Policy', value: 'same-origin' },
]

export default {
  poweredByHeader: false,
  agentRules: false, // 저장소의 AGENTS.md를 바꾸지 않게 한다
  turbopack: { root: import.meta.dirname },
  headers: async () => [{ source: '/:path*', headers }],
} satisfies NextConfig
