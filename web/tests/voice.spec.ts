import { readFileSync } from 'node:fs'
import type { Page } from '@playwright/test'
import { numbers, spoken } from '@/lib/ai/numbers'
import { EXAMPLES } from '@/lib/ai/examples'
import { LLM } from '../playwright.config'
import { expect, fresh, GAON, sql, test } from './help'

/** 시험이 흉내 내는 브라우저의 음성 기능. 실제 마이크와 목소리는 쓰지 않는다 */
type Fake = {
  made: { lang: string; interimResults: boolean; calls: string[]; onstart: () => void; onresult: (e: unknown) => void; onerror: (e: unknown) => void; onend: () => void }[]
  used: string[]
  said: { text: string; lang: string; voice?: { name: string }; onend: () => void; onerror: () => void }[]
  cancelled: number
}
type Has = { recognition?: boolean; synthesis?: boolean; voices?: [string, string, boolean][]; refuse?: boolean }
declare const fake: Fake

async function open(page: Page, as: (who: Awaited<ReturnType<typeof fresh>>, path: string) => Promise<unknown>, has: Has = {}) {
  await page.addInitScript((h: Has) => {
    const f: Fake = { made: [], used: [], said: [], cancelled: 0 }
    const put = (name: string, value: unknown) => Object.defineProperty(window, name, { value, configurable: true, writable: true })
    put('fake', f)
    class Recognition {
      calls: string[] = []
      constructor() {
        f.made.push(this as never)
      }
      start() {
        this.calls.push('start')
        if (h.refuse) throw new Error('refused')
      }
      stop() {
        this.calls.push('stop')
      }
      abort() {
        this.calls.push('abort')
      }
    }
    for (const name of ['SpeechRecognition', 'webkitSpeechRecognition']) h.recognition === false ? delete (window as never)[name] : put(name, Recognition)
    // 플랫폼이 말소리를 직접 받으려 하면 남는다
    put('MediaRecorder', class { constructor() { f.used.push('MediaRecorder') } })
    if (navigator.mediaDevices) navigator.mediaDevices.getUserMedia = async () => (f.used.push('getUserMedia'), Promise.reject(new Error('no')))
    if (h.synthesis === false) {
      delete (window as never)['SpeechSynthesisUtterance']
      return
    }
    put('SpeechSynthesisUtterance', class { constructor(public text: string) {} })
    const voices = (h.voices ?? [['English', 'en-US', true], ['원격', 'ko-KR', false], ['유나', 'ko-KR', true]]).map(([name, lang, localService]) => ({ name, lang, localService }))
    put('speechSynthesis', { getVoices: () => voices, speak: (u: never) => f.said.push(u), cancel: () => f.cancelled++ })
  }, has)
  await as(await fresh(GAON), '/ai')
}

const box = (page: Page) => page.getByLabel('질문', { exact: true })
const press = (page: Page, name: string) => page.getByRole('button', { name, exact: true }).click()
const status = (page: Page) => page.getByRole('status')
const script = (question: string, replies: unknown[]) => fetch(`${LLM}/script`, { method: 'POST', body: JSON.stringify({ question, replies }) })
const sent = async (question: string): Promise<unknown[]> => (await fetch(`${LLM}/?${new URLSearchParams({ question })}`)).json()

/** 마이크를 켜고 말한다. 뒤로 갈수록 고쳐진 문장이 온다 */
async function say(page: Page, ...heard: string[]) {
  await page.evaluate((all) => {
    const speech = fake.made.at(-1)!
    speech.onstart()
    for (const text of all) speech.onresult({ results: [[{ transcript: text }]] })
  }, heard)
}
const end = (page: Page, error?: string) =>
  page.evaluate((e) => {
    const speech = fake.made.at(-1)!
    if (e) speech.onerror({ error: e })
    speech.onend()
  }, error)
const listen = async (page: Page) => {
  await press(page, '말로 묻기')
  const start = page.getByRole('button', { name: '말하기 시작' })
  if (await start.isVisible()) await start.click()
}

const QUESTIONS = [
  '사업 목표를 80%도 못 채운 항목이 뭐야',
  '올해 취업률이 얼마야',
  '컴퓨터공학과 취업률이 작년보다 얼마나 변했어',
  '현장실습에 참여한 학생과 안 한 학생의 취업률을 비교해 줘',
  '취업률이 가장 높은 학과가 어디야',
  '지역 정주율 목표를 얼마나 달성했어',
  '취업대상자에서 빠지는 사람은 누구야',
  '현장실습을 12주 하면 몇 학점을 인정받아',
  '실습지원비는 얼마를 받을 수 있어',
  '참여 기업이 작년보다 늘었어',
]

test('VOI-01 말한 질문 10개가 화면에 적히고, 묻기를 누르기 전에는 AI에 보내지 않는다', async ({ page, as }) => {
  await open(page, as)
  for (const [i, question] of QUESTIONS.entries()) {
    await script(question, [{ content: `${i + 1}번째 답입니다.` }])
    const requests: string[] = []
    const watch = (r: { method: () => string; url: () => string }) => /\/_next\/static\/media\/.+\.woff2$/.test(r.url()) || requests.push(`${r.method()} ${r.url()}`) // 새 글자가 적히면 우리 서버에서 그 글자의 글꼴 조각을 받는다
    page.on('request', watch)
    await listen(page)
    await say(page, question.slice(0, 5))
    await expect(status(page)).toHaveText('듣고 있습니다. 말을 마치면 문장을 적습니다.')
    await expect(box(page)).toHaveValue(question.slice(0, 5).trim())
    await expect(page.getByRole('button', { name: '묻기', exact: true })).toBeDisabled()
    await say(page, ` ${question}`)
    await end(page)
    await expect(status(page)).toHaveText("알아들은 문장을 확인하고, 틀린 곳을 고친 뒤 '묻기'를 누르세요.")
    await expect(box(page)).toHaveValue(question)
    await expect(box(page)).toBeEditable()
    expect(requests).toEqual([])
    expect(await sent(question)).toEqual([])
    page.off('request', watch)
    await press(page, '묻기')
    await expect(page.getByRole('article', { name: '답변' }).first()).toContainText(`${i + 1}번째 답입니다.`)
    expect(await sent(question)).toHaveLength(1)
  }
  expect(await page.evaluate(() => fake.made.map((r) => [r.lang, r.calls.join()]))).toEqual(QUESTIONS.map(() => ['ko-KR', 'start']))
})

test('VOI-01 잘못 알아들은 문장은 고쳐서 묻고, 그만둔 뒤에 온 결과는 적지 않는다', async ({ page, as }) => {
  await open(page, as)
  const [heard, fixed] = ['취없률을 알려 줘', '취업률을 고쳐서 알려 줘']
  await script(fixed, [{ content: '답입니다.' }])
  await box(page).fill('먼저 적은 글')
  await listen(page)
  // 시작했다는 응답이 없으면 그만둘 수 있다
  await expect(status(page)).toContainText('마이크를 준비하고 있습니다')
  await press(page, '취소')
  await say(page, '늦게 온 문장')
  await end(page)
  await expect(box(page)).toHaveValue('먼저 적은 글')
  await expect(status(page)).toBeEmpty()

  await listen(page)
  await say(page, heard)
  await press(page, '그만 말하기')
  await expect(status(page)).toHaveText('알아들은 문장을 적고 있습니다.')
  await end(page)
  expect(await page.evaluate(() => fake.made.map((r) => r.calls.join()))).toEqual(['start,abort', 'start,stop'])
  await box(page).fill(fixed)
  await press(page, '묻기')
  await expect(page.getByRole('article', { name: '답변' })).toContainText(fixed)
  expect([await sent(heard), (await sent(fixed)).length]).toEqual([[], 1])
})

const typed = async (page: Page, question: string) => {
  await script(question, [{ content: '글로 물은 답입니다.' }])
  await box(page).fill(question)
  await press(page, '묻기')
  await expect(page.getByRole('article', { name: '답변' }).first()).toContainText('글로 물은 답입니다.')
}

test('VOI-02 음성을 지원하지 않는 브라우저에서는 글로 묻는다', async ({ page, as }) => {
  await open(page, as, { recognition: false, synthesis: false })
  await expect(page.getByText('이 브라우저에서는 말로 물을 수 없습니다. 같은 질문을 글로 물을 수 있습니다.')).toBeVisible()
  await expect(page.getByRole('button', { name: '말로 묻기' })).toHaveCount(0)
  await typed(page, '지원하지 않는 브라우저에서 글로 묻기')
  await expect(page.getByRole('button', { name: '답변 듣기' })).toHaveCount(0)
})

test('VOI-02 마이크를 거부하거나 인식하지 못하면 이유를 알리고 글로 묻는다', async ({ page, as }) => {
  await open(page, as)
  const cases = [['not-allowed', '마이크 사용이 허용되지 않아'], ['service-not-allowed', '마이크 사용이 허용되지 않아'], ['audio-capture', '마이크를 찾지 못했습니다'], ['no-speech', '말소리를 알아듣지 못했습니다'], ['network', '음성 인식을 지금 쓸 수 없습니다'], [undefined, '말소리를 알아듣지 못했습니다']] as const
  for (const [error, message] of cases) {
    await box(page).fill('적어 둔 글')
    await listen(page)
    await end(page, error)
    await expect(status(page), error).toContainText(message)
    await expect(status(page), error).toContainText('글로 물어보세요')
    await expect(box(page)).toHaveValue('적어 둔 글')
    await typed(page, `${error} 다음에 글로 묻기`)
  }
})

test('VOI-02 시작하지 못하는 브라우저에서도 글로 묻는다', async ({ page, as }) => {
  await open(page, as, { refuse: true })
  await listen(page)
  await expect(status(page)).toContainText('음성 인식을 지금 쓸 수 없습니다')
  await typed(page, '시작하지 못한 다음에 글로 묻기')
})

test('VOI-03 쓰기 전에 전송을 알리고, 말소리를 받거나 남기지 않는다', async ({ page, as }) => {
  await open(page, as)
  await press(page, '말로 묻기')
  const notice = page.getByRole('group', { name: '말로 묻기 전에' })
  await expect(notice).toContainText('말소리가 브라우저를 만든 회사의 서버로 보내질 수 있습니다.')
  await expect(notice).toContainText('이 플랫폼은 말소리를 받거나 저장하지 않습니다.')
  expect(await page.evaluate(() => fake.made.length)).toBe(0)
  await press(page, '그만두기')
  await expect(notice).toHaveCount(0)
  expect(await page.evaluate(() => fake.made.length)).toBe(0)

  const question = '말로 물은 문장은 기록에 남지 않는다'
  await script(question, [{ content: '답입니다.' }])
  const posts: { type?: string; body: string }[] = []
  page.on('request', (r) => r.method() !== 'GET' && posts.push({ type: r.headers()['content-type'], body: r.postData() ?? '' }))
  await listen(page)
  await expect(notice).toHaveCount(0)
  await say(page, question)
  await end(page)
  await press(page, '묻기')
  await expect(page.getByRole('article', { name: '답변' })).toContainText('답입니다.')
  // 서버로 간 것은 확인하고 보낸 문장뿐이다
  expect(posts.map((p) => [p.type?.split(';')[0], JSON.parse(p.body)])).toEqual([['text/plain', [question]]])
  expect(await page.evaluate(() => [fake.used, localStorage.length, sessionStorage.length])).toEqual([[], 0, 0])
  expect(readFileSync(process.env.SERVER_LOG as string, 'utf8')).not.toContain(question)
})

test('VOI-04 화면의 답과 같은 숫자와 단위를 한국어 목소리로 읽고, 근거를 함께 보인다', async ({ page, as }) => {
  await open(page, as)
  const [now] = await sql(`select m.value::text as shown, m.numerator::text as people from svc.metric_progress m join svc.published_university p using (release_id, university_id)
    where university_id = 1 and metric_code = 'EMP_RATE' and ref_year = 2026 and department_key = '*' and segment = '*' order by formula_version desc`)
  const question = '답을 소리로 읽어 줘'
  await script(question, [{ calls: [['employment_rate', { year: 2026 }]] }, { content: `- 2026년 졸업자의 취업률은 ${Number(now.shown).toFixed(1)}%입니다.\n- 취업자는 ${Number(now.people)}명입니다. (2026-12-20 기준)` }])
  await box(page).fill(question)
  await press(page, '묻기')
  const answer = page.getByRole('article', { name: '답변' })
  await press(page, '답변 듣기')
  const said = await page.evaluate(() => fake.said.map((u) => [u.text, u.lang, u.voice?.name]))
  expect(said).toEqual([
    [`2026년 졸업자의 취업률은 ${Number(now.shown).toFixed(1)} 퍼센트입니다.`, 'ko-KR', '유나'],
    [`취업자는 ${Number(now.people)}명입니다. (2026년 12월 20일 기준)`, 'ko-KR', '유나'],
  ])
  expect(numbers(said.map(([text]) => text).join('\n'))).toEqual(numbers(await answer.locator('.said').innerText()).map((n) => ({ ...n, text: expect.any(String) })))
  await expect(answer.getByRole('listitem').first()).toHaveText('취업률 (산식 버전 1, 2026-12-20 기준)')

  // 마지막 줄까지 읽으면 단추가 돌아온다
  await page.evaluate(() => fake.said[0]!.onend())
  await expect(answer.getByRole('button', { name: '그만 듣기' })).toBeVisible()
  await page.evaluate(() => fake.said[1]!.onend())
  await press(page, '답변 듣기')
  await press(page, '그만 듣기')
  // 듣는 동안 말로 물으면 읽기를 멈춘다
  await press(page, '답변 듣기')
  const before = await page.evaluate(() => fake.cancelled)
  await listen(page)
  expect(await page.evaluate(() => fake.cancelled)).toBeGreaterThan(before)
  await press(page, '취소')
  await press(page, '답변 듣기')
  await page.evaluate(() => fake.said.at(-1)!.onerror())
  await expect(answer.getByRole('alert')).toHaveText('소리로 읽지 못했습니다. 글로 확인하세요.')
})

test('VOI-04 예시 답변과 숫자 경고는 읽을 때도 먼저 알린다', async ({ page, as }) => {
  await open(page, as)
  const [example, wrong] = ['예시 답변을 읽어 줘', '지어낸 숫자를 읽어 줘']
  await script(example, [{ status: 429 }])
  await script(wrong, [{ content: '취업률은 98.7%입니다.' }])
  const heard = async (question: string) => {
    await box(page).fill(question)
    await press(page, '묻기')
    const answer = page.getByRole('article', { name: '답변' }).first()
    await expect(answer).toContainText(question)
    const from = await page.evaluate(() => fake.said.length)
    await answer.getByRole('button', { name: '답변 듣기' }).click()
    return page.evaluate((n) => fake.said.slice(n).map((u) => u.text), from)
  }
  expect((await heard(example))[0]).toBe('미리 준비한 예시 답변입니다. 숫자는 이 대학의 실적이 아닙니다.')
  expect(await heard(wrong)).toEqual(['주의하세요. 조회 결과에 없는 숫자가 답에 있습니다. 화면을 확인하세요.', '취업률은 98.7 퍼센트입니다.'])
})

test('VOI-04 한국어 목소리가 없으면 읽지 않고 알린다', async ({ page, as }) => {
  await open(page, as, { voices: [['English', 'en-US', true]] })
  await typed(page, '한국어 목소리가 없는 기기')
  await press(page, '답변 듣기')
  await expect(page.getByRole('article', { name: '답변' }).getByRole('alert')).toContainText('한국어 목소리가 없어 읽을 수 없습니다')
  expect(await page.evaluate(() => fake.said)).toEqual([])
})

test('VOI-04 읽을 글로 바꾸는 규칙', () => {
  expect(spoken('- 전년보다 −4.0%p 낮고, 달성률은 75.5% 입니다.\n\n- 증가율 +3.4 %포인트')).toEqual(['전년보다 마이너스 4.0 퍼센트포인트 낮고, 달성률은 75.5 퍼센트 입니다.', '증가율 플러스 3.4 퍼센트포인트'])
  expect(spoken('2024-2026년, 1,234명, –2.5%p (2026-12-06 기준)')).toEqual(['2024에서 2026년, 1,234명, 마이너스 2.5 퍼센트포인트 (2026년 12월 6일 기준)'])
  // 실제 LLM의 답 90개와 예시 답변에서 숫자, 단위, 부호가 바뀌지 않는다
  const { results } = JSON.parse(readFileSync('../docs/results/phase-7-answers.json', 'utf8')) as { results: { text: string }[] }
  const read = (text: string) => numbers(text).map((n) => `${n.sign}${n.value}${n.unit}`)
  for (const { text } of [...results, ...EXAMPLES]) {
    const said = spoken(text).join('\n')
    expect(said).not.toMatch(/[%−–]/)
    expect(read(said.replace(/마이너스 /g, '-').replace(/플러스 /g, '+'))).toEqual(read(text))
  }
})
