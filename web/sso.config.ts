import { defineConfig } from '@playwright/test'

/** 로컬의 진짜 로그인 서버(Keycloak)로 확인한다. 화면은 web/.env.local의 DB를 읽는다. README의 '대학 계정으로 로그인'을 먼저 한다 */
export default defineConfig({
  testDir: 'tests-sso',
  workers: 1,
  reporter: 'list',
  use: { baseURL: 'http://localhost:3000', locale: 'ko-KR', trace: 'off' },
  webServer: { command: 'npx next start -H 127.0.0.1 -p 3000', url: 'http://127.0.0.1:3000/login', reuseExistingServer: true },
})
