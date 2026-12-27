import { defineConfig } from '@playwright/test'

if (!process.env.EVAL_OUTPUT) throw new Error('저장소의 맨 위 폴더에서 uv run python tests/web/evaluate.py로 실행하세요')

/** 실제 LLM에 평가 질문 30개를 묻는다 (AI-01). 화면이 쓰는 것과 같은 코드를 부르며, 시험용으로 복사한 DB를 읽는다 */
export default defineConfig({ testDir: 'tests-eval', reporter: 'line', timeout: 1_800_000 })
