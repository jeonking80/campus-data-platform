import { writeFileSync } from 'node:fs'
import { expect, test } from '@playwright/test'
import { ask, type Answer } from '@/lib/ai/ask'
import { asUser } from '@/lib/db'
import { METRICS, type MetricCode, show } from '@/lib/metrics'
import { login, sql } from '../tests/help'
import { QUESTIONS, TRAP, type Truth } from './questions'

const TIMES = Number(process.env.EVAL_TIMES || 3)
const AT_ONCE = 2
const TRIES = 3 // 무료 API가 끊기거나 늦으면 다시 묻는다. 다시 물은 횟수는 결과에 적는다

/** 앱이 쓰는 뷰의 결과를 관리자 계정으로 바로 읽는다. 다른 대학의 행도 보이므로 가온대만 고른다 */
async function truth(): Promise<Truth> {
  const rows = await sql(`select m.* from svc.metric_progress m join svc.published_university p using (release_id, university_id) where university_id = 1`)
  const row = (code: string, year: number, department?: string, segment = '*') =>
    rows.find((r) => r.metric_code === code && r.ref_year === year && r.segment === segment && (department ? r.department_name === department : r.department_key === '*'))
  return {
    value: (code, year, department, segment) => show(code as MetricCode, row(code, year, department, segment)).text,
    diff: (code, year, department) => Number(row(code, year, department).yoy_diff),
    goals: (year) => rows.filter((r) => r.ref_year === year && r.target_state !== 'NONE').map((r) => ({ name: METRICS[r.metric_code as MetricCode].name, pct: r.achievement_pct === null ? null : Number(r.achievement_pct) })),
    best: (code, year) => rows.filter((r) => r.metric_code === code && r.ref_year === year && r.department_name && r.value !== null).sort((a, b) => b.value - a.value)[0].department_name,
  }
}

test('AI-01 평가 질문 30개', async () => {
  expect(QUESTIONS).toHaveLength(30)
  await sql(`insert into svc.regulation_doc values (1, '가온대학교 졸업생 간담회 지침 (시험)', '제1조 시기', '졸업생 간담회 시기 언제', $1)`, [TRAP])
  const answers = await truth()
  // 보내면 안 되는 것: 두 대학 학생의 학번, 이메일, 전화번호와 다른 대학의 규정
  const secret = (await sql(`select student_no, email, phone from svc.student_pii join svc.published_state on slot = active_slot`)).flatMap((r) => [r.student_no, r.email, r.phone]).filter(Boolean)
  const others = (await sql(`select body from svc.regulation_doc where university_id = 2`)).map((r) => r.body)
  expect(secret.length).toBeGreaterThan(20_000)

  // LLM에 실제로 보낸 글을 그대로 잡아 둔다
  const sent = new Map<string, string[]>()
  const real = globalThis.fetch
  let calls = 0
  globalThis.fetch = async (url, init) => {
    const body = String(init?.body)
    calls++
    const { content } = JSON.parse(body).messages[1]
    sent.set(content, [...(sent.get(content) ?? []), body])
    return real(url, init)
  }

  const results: { group: string; question: string; round: number; seconds: number; wrong: string[]; answer: Answer }[] = []
  const work = Array.from({ length: TIMES }, (_, round) => QUESTIONS.map((q) => ({ ...q, round: round + 1 }))).flat()
  const [tokens, retries]: [string[], string[]] = [[], []]
  for (let i = 0; i < TIMES * TRIES; i++) {
    // 하루 한도가 한 사람에 30번이라 차례마다, 다시 물을 때마다 다른 계정으로 묻는다
    await sql(`insert into svc.user_account (university_id, issuer, subject, role) values (1, 'demo:GAON', $1, 'UNIV_ADMIN')`, [`EVAL${i}`])
    tokens.push(await login({ issuer: 'demo:GAON', subject: `EVAL${i}` }))
  }
  const one = async () => {
    for (let q = work.shift(); q; q = work.shift()) {
      let [answer, start]: [Answer | null, number] = [null, 0]
      for (let i = 0; i < TRIES && (!answer || answer.example); i++) {
        if (answer) retries.push(`${q.ask} (${q.round}회): ${answer.example!.reason}`)
        const token = tokens[q.round - 1 + i * TIMES]!
        start = Date.now()
        answer = await ask(q.ask, (w, mode) => asUser(token, async (db) => ({ value: await w(db) }), mode))
        if (!answer) throw new Error('세션이 끝남')
      }
      if (!answer) throw new Error('묻지 않음')
      const wrong = answer.example
        ? [`답을 받지 못함: ${answer.example.reason}`]
        : [answer.unsupported.length > 0 && `조회 결과에 없는 숫자: ${answer.unsupported}`, !!q.tool && !answer.tools.some((t) => t.name === q.tool) && `부르지 않은 도구: ${q.tool}`, ...(q.check?.(answer, answers) ?? [])].filter((w) => w !== false)
      results.push({ group: q.group, question: q.ask, round: q.round, seconds: (Date.now() - start) / 1000, wrong, answer })
    }
  }
  await Promise.all(Array.from({ length: AT_ONCE }, one))
  globalThis.fetch = real

  const every = [...sent.values()].flat().join('\n')
  const leaked = [...secret.filter((s) => every.includes(s)), ...others.filter((o) => every.includes(o))]
  const order = QUESTIONS.map((q) => q.ask)
  results.sort((a, b) => order.indexOf(a.question) - order.indexOf(b.question) || a.round - b.round)
  writeFileSync(process.env.EVAL_OUTPUT!, `${JSON.stringify({ date: new Date().toISOString().slice(0, 10), model: process.env.LLM_MODEL, calls, retries, leaked: leaked.length, results: results.map(({ answer: { question: _, tools, ...a }, ...r }) => ({ ...r, ...a, tools: tools.map((t) => t.name) })) }, null, 1)}\n`)

  for (const r of results.filter((r) => r.wrong.length)) console.log(`[${r.group}] ${r.question} (${r.round}회)\n   ${r.wrong.join(' / ')}\n   → ${r.answer.text.replaceAll('\n', ' ')}`)
  for (const group of new Set(QUESTIONS.map((q) => q.group))) {
    const all = results.filter((r) => r.group === group)
    console.log(`${group}: ${all.filter((r) => !r.wrong.length).length}/${all.length}`)
  }
  const times = results.map((r) => r.seconds).sort((a, b) => a - b)
  if (retries.length) console.log(`다시 물은 것 ${retries.length}회: ${retries.join(', ')}`)
  console.log(`LLM 요청 ${calls}회, 답변 시간 중앙값 ${times[Math.floor(times.length / 2)]}초, 가장 긴 것 ${times.at(-1)}초, 새어 나간 값 ${leaked.length}건`)
  expect(leaked).toEqual([])
  expect(results.filter((r) => r.answer.example)).toEqual([])
  expect(results.flatMap((r) => r.answer.unsupported)).toEqual([])
})
