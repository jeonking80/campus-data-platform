import { defineConfig } from '@playwright/test'

if (!process.env.TEST_ADMIN_URL) throw new Error('저장소의 맨 위 폴더에서 uv run python tests/web/run.py로 실행하세요')

export const PORT = 3101
export const CLOSED = 3102 // 체험 로그인, SSO, 엑셀 올리기, AI를 모두 끈 서버
export const LLM = 'http://127.0.0.1:3105'

// 서버의 기록에 개인정보가 없는지 시험이 읽는다
const server = (port: number, env = {}) => ({ command: `npx next start -H 127.0.0.1 -p ${port} >> "$SERVER_LOG" 2>&1`, url: `http://127.0.0.1:${port}/login`, env, reuseExistingServer: false })

export default defineConfig({
  testDir: 'tests',
  fullyParallel: true,
  workers: 2,
  forbidOnly: !!process.env.CI,
  reporter: 'list',
  use: { baseURL: `http://localhost:${PORT}`, locale: 'ko-KR', trace: 'off' },
  webServer: [
    server(PORT, { APP_URL: `http://localhost:${PORT}`, LLM_API_KEY: 'fake-llm-key-for-test', LLM_BASE_URL: LLM, LLM_MODEL: 'fake', LLM_TIMEOUT_MS: '3000' }),
    server(CLOSED, { DEMO_LOGIN: '0', APP_URL: '', INDUSTRY_INBOX: '', LLM_API_KEY: '', LLM_BASE_URL: LLM }),
    { command: 'node tests/fake-llm.mjs 3105', url: `${LLM}/?question=`, reuseExistingServer: false },
  ],
})
