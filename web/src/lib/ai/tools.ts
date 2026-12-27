import type { PoolClient } from 'pg'
import { metrics, type Metrics, type Release } from '../dashboard'
import { achievement, ALL, growth, LEVELS, period, progress, target } from '../industry'
import { amount, difference, METRICS, type MetricCode, PERIOD, type Row, STATUS } from '../metrics'

/** 조회한 것 한 줄. AI에 보내는 것과 화면에 보이는 것이 같다. 비공개 값은 숨겼다는 것만 적는다 */
export type Line = { [name: string]: string | true }
/** 답변의 근거. 도구가 적으며 AI가 적지 않는다 */
export type Evidence = { name: string; detail: string }
export type Found = { lines: Line[]; note?: string; evidence: Evidence[] }

type Input = { [name: string]: unknown }
type Tool = { name: string; description: string; properties: { [name: string]: object }; required?: string[]; run: (db: PoolClient, input: Input, asOf: string) => Promise<Found> }

/** 도구에 넣은 값이 맞지 않음. 이유를 AI에 알려 다시 부르게 한다 */
export class WrongInput extends Error {}

const EMPLOYMENT = ['EMP_RATE', 'EMP_INFO_RATE', 'LOCAL_EMP_COUNT', 'LOCAL_SETTLE_RATE', 'LOCAL_EMP_RATE', 'OUTSIDE_EMP_RATE', 'WEIGHTED_EMP_RATE'] satisfies MetricCode[]
const BY_DEPARTMENT = ['EMP_RATE', 'EMP_INFO_RATE', 'LMS_COMPLETION_RATE', 'PROGRAM_PART_RATE', 'PROGRAM_COMPLETION_RATE'] satisfies MetricCode[]

const names = (codes: MetricCode[]) => codes.map((c) => METRICS[c].name)
const metric = (codes: MetricCode[], description: string) => ({ type: 'string', enum: names(codes), description })
const YEAR = { type: 'integer', description: '연도 네 자리. 정하지 않으면 가장 최근 연도' }
const DEPARTMENT = { type: 'string', description: '학과 이름. 정하지 않으면 볼 수 있는 전체 범위' }

function pick(codes: MetricCode[], input: unknown, fallback?: MetricCode): MetricCode {
  const found = input === undefined && fallback ? fallback : codes.find((c) => METRICS[c].name === input)
  if (!found) throw new WrongInput(`지표는 다음 가운데 하나여야 합니다: ${names(codes).join(', ')}`)
  return found
}

function number(input: unknown, name: string): number | undefined {
  if (input === undefined || input === null) return undefined
  const value = Number(input)
  if (!Number.isFinite(value)) throw new WrongInput(`${name}은 숫자여야 합니다`)
  return value
}

const compact = (text: string) => text.replace(/\s/g, '')

/** 학과 이름을 키로 바꾼다. 볼 수 있는 학과에서만 찾는다 */
function department(all: Metrics, input: unknown): { key: string; name: string | null } {
  if (input === undefined || input === null || input === '') return all.scope
  const known = new Map(all.rows.filter((r) => r.department_key !== '*').map((r) => [r.department_key, r.department_name ?? r.department_key]))
  const found = [...known].find(([, name]) => compact(name) === compact(String(input)))
  if (!found) throw new WrongInput(`볼 수 있는 학과가 아닙니다. 볼 수 있는 학과: ${[...known.values()].join(', ')}`)
  return { key: found[0], name: found[1] }
}

const none = (years: number[], year: number | undefined): Found => ({
  lines: [],
  note: `${year ? `${year}년의 ` : ''}자료가 없습니다.${years.length ? ` 자료가 있는 연도: ${years.join(', ')}` : ''}`,
  evidence: [],
})

const evidence = (code: MetricCode, row: Row, asOf: string): Evidence => ({ name: METRICS[code].name, detail: `산식 버전 ${row.formula_version}, ${asOf} 기준` })

const head = (code: MetricCode, row: Row, group: string | null = row.department_name): Line => ({
  지표: METRICS[code].name,
  범위: group ?? '대학 전체',
  기간: period(code, row.ref_year) + (row.period_state && PERIOD[row.period_state] ? ` (${PERIOD[row.period_state]})` : ''),
})

/** 값 하나. 비율의 분자와 분모는 공개한 값에만 있다 */
function value(code: MetricCode, row: Row | undefined, name = '값'): Line {
  if (!row) return { [name]: '자료 없음' }
  if (row.status === 'SUPPRESSED') return { suppressed: true }
  return { [name]: row.status === 'OK' ? amount(code, row.value) : STATUS[row.status] }
}

const people = (code: MetricCode, row: Row): Line => {
  const { parts } = METRICS[code] as { parts?: [string, string] }
  return parts && row.status === 'OK' ? { [parts[0]]: `${Number(row.numerator)}`, [parts[1]]: `${Number(row.denominator)}` } : {}
}

const way = (diff: number) => (diff > 0 ? '높음' : diff < 0 ? '낮음' : '같음')

/** 화면에 적힌 값끼리의 차이. 소수 첫째 자리의 정수로 바꿔 빼므로 오차가 없다 */
const minus = (a: Row, b: Row) => (Math.round(Number(a.value) * 10) - Math.round(Number(b.value) * 10)) / 10

export const TOOLS: Tool[] = [
  {
    name: 'employment_rate',
    description: '취업률과 취업 관련 지표의 값 하나를 조회한다. 대학 전체나 학과 하나.',
    properties: { metric: metric(EMPLOYMENT, '정하지 않으면 취업률'), year: YEAR, department: DEPARTMENT },
    async run(db, input, asOf) {
      const [all, code, year] = [await metrics(db), pick(EMPLOYMENT, input.metric, 'EMP_RATE'), number(input.year, 'year')]
      const place = department(all, input.department)
      const rows = all.rows.filter((r) => r.metric_code === code && r.department_key === place.key).sort((a, b) => b.ref_year - a.ref_year)
      const row = year ? rows.find((r) => r.ref_year === year) : rows[0]
      if (!row) return none(rows.map((r) => r.ref_year), year)
      return { lines: [{ ...head(code, row), ...value(code, row), ...people(code, row) }], evidence: [evidence(code, row, asOf)] }
    },
  },
  {
    name: 'compare_previous_year',
    description: '지표 하나를 전년도와 비교한다. 두 해의 값, 인원, 차이를 준다.',
    properties: { metric: metric(ALL, '비교할 지표'), year: YEAR, department: DEPARTMENT },
    required: ['metric'],
    async run(db, input, asOf) {
      const [all, code, year] = [await metrics(db), pick(ALL, input.metric), number(input.year, 'year')]
      const place = department(all, input.department)
      const rows = all.rows.filter((r) => r.metric_code === code && r.department_key === place.key).sort((a, b) => b.ref_year - a.ref_year)
      const row = year ? rows.find((r) => r.ref_year === year) : rows[0]
      if (!row) return none(rows.map((r) => r.ref_year), year)
      const before = rows.find((r) => r.ref_year === row.ref_year - 1)
      const lines: Line[] = [{ ...head(code, row), ...value(code, row), ...people(code, row) }, before ? { ...head(code, before), ...value(code, before), ...people(code, before) } : { 기간: period(code, row.ref_year - 1), 값: '자료 없음' }]
      // 두 해 가운데 하나라도 숨겼으면 차이도 숨긴다. 차이로 숨긴 값을 알아낼 수 있다
      if (row.yoy_status === 'SUPPRESSED') lines.push({ 비교: '전년 대비', suppressed: true })
      else lines.push({ 비교: '전년 대비', ...(row.yoy_status === 'OK' ? { 차이: difference(code, row.yoy_diff), 방향: way(Number(row.yoy_diff)) } : { 차이: STATUS.NOT_COMPUTABLE }) })
      return { lines, evidence: [evidence(code, row, asOf)] }
    },
  },
  {
    name: 'project_performance',
    description: '산학협력 사업의 실적, 목표, 달성률을 조회한다. 대학 전체의 값만 있다. 지표를 정하지 않으면 목표가 있는 항목을 모두 준다. 참여 기업, 현장실습, 비교과, 교육 이수율의 실적도 이 도구로 조회한다.',
    properties: { metric: metric(ALL, '지표 하나만 볼 때'), year: YEAR, below: { type: 'number', description: '달성률이 이 값(%) 미만인 항목만 볼 때' } },
    async run(db, input, asOf) {
      const [rows, below, asked] = [(await progress(db)).filter((r) => r.segment === '*'), number(input.below, 'below'), number(input.year, 'year')]
      const code = input.metric === undefined ? undefined : pick(ALL, input.metric)
      const wanted = rows.filter((r) => (code ? r.metric_code === code : r.target_state !== 'NONE'))
      const years = [...new Set(wanted.map((r) => r.ref_year))]
      const year = asked ?? years[0]
      const now = wanted.filter((r) => r.ref_year === year)
      if (!now.length) return none(years, year)
      const shown = below === undefined ? now : now.filter((r) => r.achievement_pct !== null && Number(r.achievement_pct) < below)
      const unknown = below === undefined ? [] : now.filter((r) => r.achievement_pct === null)
      const lines = shown.map((r): Line => {
        const c = r.metric_code as MetricCode
        const goal: Line = r.target_state === 'NONE' ? {} : { 목표: target(c, r) }
        if (r.status === 'SUPPRESSED') return { ...head(c, r), suppressed: true }
        const rest = Object.entries({ 달성률: achievement(r), 판정: r.achievement_level && LEVELS[r.achievement_level], '기준연도 대비 증가율': growth(c, r) }).filter((e): e is [string, string] => !!e[1])
        return { ...head(c, r), ...value(c, r, '실적'), ...goal, ...Object.fromEntries(rest) }
      })
      const names = unknown.map((r) => METRICS[r.metric_code as MetricCode].name).join(', ')
      return {
        lines,
        note: [below !== undefined && `달성률이 ${below}% 미만인 항목은 ${shown.length}개입니다.`, names && `달성률이 없어 비교하지 못한 항목: ${names}`].filter(Boolean).join(' ') || undefined,
        evidence: (shown.length ? shown : now).map((r) => evidence(r.metric_code as MetricCode, r, asOf)),
      }
    },
  },
  {
    name: 'compare_groups',
    description: '집단을 비교한다. by가 internship이면 현장실습 참여 학생과 미참여 학생의 취업률, department이면 학과별 값을 높은 순서로 준다. 두 학과의 차이는 departments에 두 학과를 넣는다.',
    properties: {
      by: { type: 'string', enum: ['internship', 'department'] },
      metric: metric(BY_DEPARTMENT, '학과를 비교할 지표. 정하지 않으면 취업률'),
      year: YEAR,
      departments: { type: 'array', items: { type: 'string' }, description: '이 학과들만 비교할 때' },
    },
    required: ['by'],
    async run(db, input, asOf) {
      const asked = number(input.year, 'year')
      if (input.by === 'internship') {
        const rows = (await progress(db)).filter((r) => r.metric_code === 'EMP_RATE' && r.segment !== '*')
        const years = [...new Set(rows.map((r) => r.ref_year))]
        const at = (segment: string) => rows.find((r) => r.ref_year === (asked ?? years[0]) && r.segment === segment)
        const [yes, no] = [at('INTERN'), at('NO_INTERN')]
        if (!yes || !no) return none(years, asked)
        return {
          lines: [{ ...head('EMP_RATE', yes, '현장실습 참여'), ...value('EMP_RATE', yes), ...people('EMP_RATE', yes) }, { ...head('EMP_RATE', no, '현장실습 미참여'), ...value('EMP_RATE', no), ...people('EMP_RATE', no) }, gap('EMP_RATE', yes, no, '현장실습 참여', '현장실습 미참여')],
          note: '두 집단의 차이이며 실습의 효과를 뜻하지 않습니다.',
          evidence: [evidence('EMP_RATE', yes, asOf)],
        }
      }
      if (input.by !== 'department') throw new WrongInput('by는 internship이나 department여야 합니다')
      const [all, code] = [await metrics(db), pick(BY_DEPARTMENT, input.metric, 'EMP_RATE')]
      const keys = Array.isArray(input.departments) ? input.departments.map((d) => department(all, d).key) : []
      const every = all.rows.filter((r) => r.metric_code === code && r.department_key !== '*' && (!keys.length || keys.includes(r.department_key)))
      const years = [...new Set(every.map((r) => r.ref_year))].sort((a, b) => b - a)
      const rows = every.filter((r) => r.ref_year === (asked ?? years[0])).sort((a, b) => Number(b.value ?? -1) - Number(a.value ?? -1))
      const [first, second] = rows
      if (!first) return none(years, asked)
      const lines = rows.map((r): Line => ({ ...head(code, r), ...value(code, r), ...people(code, r) }))
      if (keys.length === 2 && second) lines.push(gap(code, first, second, first.department_name ?? '', second.department_name ?? ''))
      return { lines, note: keys.length ? undefined : '값이 높은 순서입니다.', evidence: [evidence(code, first, asOf)] }
    },
  },
  {
    name: 'search_rules',
    description: '지표의 정의와 산식, 대학 규정 문서를 찾는다. 계산 방법, 대상, 용어의 뜻, 학점이나 지원비 같은 규정을 물을 때 쓴다.',
    properties: { words: { type: 'array', items: { type: 'string' }, description: '찾을 핵심 낱말 2~5개. 조사를 떼고 같은 뜻의 말도 넣는다. 예: ["대학원", "진학자", "취업대상자"]' } },
    required: ['words'],
    async run(db, input) {
      const words = (Array.isArray(input.words) ? input.words : [input.words]).flatMap((w) => String(w ?? '').toLowerCase().split(/[^\p{L}\p{N}]+/u)).filter((w) => w.length > 1)
      if (!words.length) throw new WrongInput('words에 두 글자 이상의 낱말이 있어야 합니다')
      // 적어 둔 같은 뜻의 말과 조항 이름에 있으면 본문에만 있는 것보다 앞에, 드문 말일수록 앞에 둔다
      const { rows } = await db.query<{ title: string; location: string; body: string }>(
        `with hit as (select d.title, d.location, d.body, w, 3 * (position(w in lower(d.keywords || ' ' || d.location)) > 0)::int + (position(w in lower(d.body)) > 0)::int as score
           from svc.regulation_doc d cross join (select distinct unnest($1::text[])) words(w)),
         rare as (select *, count(*) over (partition by w) as docs from hit where score > 0)
         select title, location, body from rare group by 1, 2, 3 order by sum(score::numeric / docs) desc, title, location limit 3`,
        [words.slice(0, 20)],
      )
      return {
        lines: rows.map((r) => ({ 문서: r.title, 위치: r.location, 내용: r.body })),
        note: rows.length ? undefined : '찾은 문서가 없습니다.',
        evidence: rows.map((r) => ({ name: r.title, detail: r.location })),
      }
    },
  },
]

/** 두 값의 차이. 하나라도 숨겼으면 차이도 숨긴다 */
function gap(code: MetricCode, a: Row, b: Row, first: string, second: string): Line {
  const name = { 비교: `${first} − ${second}` }
  if (a.status === 'SUPPRESSED' || b.status === 'SUPPRESSED') return { ...name, suppressed: true }
  if (a.status !== 'OK' || b.status !== 'OK') return { ...name, 차이: STATUS.NOT_COMPUTABLE }
  return { ...name, 차이: difference(code, String(minus(a, b))), 방향: `${first} 쪽이 ${way(minus(a, b))}` }
}

/** AI에 알려 줄 도구의 목록. 대학을 정하는 입력은 없다. 대학은 세션에서만 정한다 */
export const SPECS = TOOLS.map(({ name, description, properties, required = [] }) => ({ type: 'function', function: { name, description, parameters: { type: 'object', properties, required, additionalProperties: false } } }))

/** 화면에 적을 도구의 이름 */
export const TOOL_NAMES: { [name: string]: string } = { employment_rate: '취업률 조회', compare_previous_year: '전년도 비교', project_performance: '사업 성과 조회', compare_groups: '집단 비교', search_rules: '규정·지표 정의 검색' }

/** AI에 알려 줄 볼 수 있는 범위 */
export async function scope(db: PoolClient, release: Release): Promise<string> {
  const all = await metrics(db)
  const departments = [...new Map(all.rows.filter((r) => r.department_name).map((r) => [r.department_key, r.department_name])).values()]
  const [now, before] = all.years
  return `대학: ${release.university}\n데이터 기준일: ${release.asOf}\n올해: ${now ?? '자료 없음'}\n작년: ${before ?? '자료 없음'}\n내년: ${now ? `${now + 1} (자료 없음)` : '자료 없음'}\n학과: ${departments.join(', ')}`
}
