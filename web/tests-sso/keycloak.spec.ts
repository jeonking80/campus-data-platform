import { readFileSync } from 'node:fs'
import { expect, type Page, test } from '@playwright/test'

const password = /^SSO_USER_PASSWORD=(.+)$/m.exec(readFileSync('../.env', 'utf8'))?.[1] ?? ''
const IDP = /^http:\/\/localhost:\d+\/realms\//

/** 로그인 화면에서 대학을 고르고, 그 대학의 로그인 서버에 이름과 비밀번호를 넣는다 */
async function login(page: Page, place: string, user: string, secret = password) {
  await page.goto('/login')
  await page.getByRole('link', { name: place }).click()
  await expect(page).toHaveURL(IDP)
  await page.locator('#username').fill(user)
  await page.locator('#password').fill(secret)
  await page.locator('#kc-login').click()
}

const PEOPLE = [
  ['가온대학교', 'admin', '대학 관리자', '/dashboard'], ['가온대학교', 'career', '취업지원 담당자', '/dashboard'], ['가온대학교', 'project', '사업단 담당자', '/dashboard'],
  ['가온대학교', 'professor', '교수', '/dashboard'], ['가온대학교', 'student', '학생', /\/students\/[0-9a-f-]{36}$/], ['누리대학교', 'professor', '교수', '/dashboard'], ['누리대학교', 'student', '학생', /\/students\/[0-9a-f-]{36}$/],
  ['누리대학교', 'admin', '대학 관리자', '/dashboard'], ['누리대학교', 'career', '취업지원 담당자', '/dashboard'], ['누리대학교', 'project', '사업단 담당자', '/dashboard'],
  ['플랫폼 운영', 'operator', '데이터 운영자', '/operations'], ['플랫폼 운영', 'platform', '플랫폼 관리자', '/admin/universities'],
] as const
for (const [place, user, role, path] of PEOPLE)
  test(`SSO-01 ${place} ${user}: 발급자의 대학과 등록한 역할로 로그인한다`, async ({ page }) => {
    await login(page, place, user)
    await expect(page).toHaveURL(path)
    await expect(page.locator('.account')).toContainText(place === '플랫폼 운영' ? role : `${place} ${role}`)
  })

test('SSO-01 한 번 로그인하면 다시 묻지 않고, 로그아웃하면 다시 묻는다', async ({ page, context }) => {
  await login(page, '가온대학교', 'admin')
  await expect(page).toHaveURL('/dashboard')
  await context.clearCookies({ name: 'session' })
  await page.goto('/login')
  await page.getByRole('link', { name: '가온대학교' }).click()
  await expect(page).toHaveURL('/dashboard')
  await page.getByRole('button', { name: '로그아웃' }).click()
  await expect(page).toHaveURL(IDP) // 로그인 서버가 정말 로그아웃할지 묻는다
  await page.locator('#kc-logout').click()
  await expect(page).toHaveURL('/login')
  await page.getByRole('link', { name: '가온대학교' }).click()
  await expect(page.locator('#password')).toBeVisible()
})

test('SSO-06 비밀번호가 틀리거나 이 서비스에 등록하지 않은 사람은 로그인하지 못한다', async ({ page, context }) => {
  await login(page, '누리대학교', 'admin', 'wrong')
  await expect(page).toHaveURL(IDP)
  await expect(page.locator('#password')).toBeVisible()
  await login(page, '누리대학교', 'newcomer')
  await expect(page).toHaveURL('/login?error=account')
  expect((await context.cookies()).some((c) => c.name === 'session')).toBe(false)
})

test('SSO-07 로그인 서버는 등록한 주소로만 돌려보내고 PKCE가 없는 요청을 받지 않는다', async ({ page }) => {
  await page.goto('/login')
  await page.getByRole('link', { name: '가온대학교' }).click()
  await expect(page).toHaveURL(IDP)
  const good = new URL(page.url())
  const status = async (change: (url: URL) => void) => {
    const url = new URL(good)
    change(url)
    const answer = await page.request.get(url.href, { maxRedirects: 0 })
    return [answer.status(), new URL(answer.headers().location ?? 'none:').searchParams.get('error')]
  }
  expect(await status(() => {})).toEqual([200, null])
  expect(await status((u) => u.searchParams.set('redirect_uri', 'http://localhost:3000/dashboard'))).toEqual([400, null])
  expect(await status((u) => u.searchParams.delete('code_challenge'))).toEqual([302, 'invalid_request'])
  expect(await status((u) => u.searchParams.set('code_challenge_method', 'plain'))).toEqual([302, 'invalid_request'])
})
