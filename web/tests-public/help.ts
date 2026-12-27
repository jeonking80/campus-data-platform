import type { Page } from '@playwright/test'
import { LOCAL } from '../public.config'

const BLOCKED = 'Vercel이 자동 접속으로 보고 막았습니다. 몇 분 뒤에 다시 실행하세요'

/** 공개 주소는 사람이 보는 속도로 연다. 막혔으면 화면의 차이로 보지 않고 바로 알린다 */
export async function open(page: Page, url: string) {
  if (!url.startsWith(LOCAL)) await page.waitForTimeout(2000)
  const answer = await page.goto(url)
  if (answer?.headers()['x-vercel-mitigated']) throw new Error(BLOCKED)
}

export async function login(page: Page, name: string, base = '') {
  await open(page, `${base}/login`)
  // 오류 화면은 서버가 실패해도, 요청이 도중에 끊겨도 나온다. 어느 쪽인지 알 수 있게 실패한 요청을 적는다
  const failed: string[] = []
  page.on('requestfailed', (r) => failed.push(`${r.method()} ${r.url()} 끊김: ${r.failure()?.errorText}`))
  page.on('response', (r) => r.status() >= 400 && failed.push(`${r.request().method()} ${r.url()} ${r.status()} ${r.headers()['x-vercel-mitigated'] ?? ''} ${r.headers()['x-vercel-id'] ?? ''}`))
  // 로그인 단추를 누를 때 막히면 주소는 그대로이고 화면만 바뀐다
  const blocked = page.waitForResponse((r) => !!r.headers()['x-vercel-mitigated']).then(() => BLOCKED, () => null)
  await page.getByRole('button', { name, exact: true }).click()
  const broken = page.getByRole('heading', { name: '화면을 불러오지 못했습니다' })
  const arrived = page.waitForURL(name.endsWith(' 학생') ? /students\/.+/ : /dashboard|operations|admin/).then(() => null)
  const problem = await Promise.race([arrived, blocked, broken.waitFor().then(() => new Date().toISOString(), () => null)])
  if (problem) throw new Error(`${problem} 로그인하지 못함\n${failed.join('\n')}`)
}
