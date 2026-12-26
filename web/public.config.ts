import { defineConfig } from '@playwright/test'

const { DEMO_URL, HTTPS_PROXY } = process.env
if (!DEMO_URL) throw new Error('DEMO_URL에 공개 주소를 넣고 실행하세요')

export const LOCAL = 'http://127.0.0.1:3103'

/** 배포한 뒤에 공개 주소를 확인한다. 같은 결과를 올린 로컬 화면(web/.env.local의 DB)을 함께 띄워 비교한다. 엑셀은 두 곳 모두 받지 않는다 */
export default defineConfig({
  testDir: 'tests-public',
  workers: 1, // 한꺼번에 열면 Vercel이 자동 접속으로 보고 막는다
  timeout: 240_000,
  reporter: 'list',
  use: { baseURL: DEMO_URL, locale: 'ko-KR', trace: 'off', proxy: HTTPS_PROXY ? { server: HTTPS_PROXY, bypass: 'localhost,127.0.0.1' } : undefined },
  webServer: { command: 'npx next start -H 127.0.0.1 -p 3103', url: 'http://127.0.0.1:3103/login', env: { INDUSTRY_INBOX: '' }, reuseExistingServer: false },
})
