import { defineConfig } from '@playwright/test'

if (!process.env.SCENARIO) throw new Error('저장소의 맨 위 폴더에서 uv run pytest tests/local/test_scenarios.py로 실행하세요')

/** 시나리오 5의 화면. 실제 원천에서 게시한 시험용 DB를 읽는다. tests/local/test_scenarios.py가 단계마다 실행한다 */
export default defineConfig({
  testDir: 'tests-scenario',
  reporter: 'list',
  use: { baseURL: 'http://localhost:3104', locale: 'ko-KR', trace: 'off' },
  webServer: { command: 'npx next start -H 127.0.0.1 -p 3104', url: 'http://127.0.0.1:3104/login', env: { APP_URL: 'http://localhost:3104' }, reuseExistingServer: false },
})
