import type { PoolClient } from 'pg'
import type { Tone } from '@/components/badge'
import { orderBy } from './sort'

/** 참여 기업 화면이 보여주는 것. 소속 대학의 협약 기업과, 그 기업에서 한 현장실습 가운데 RLS가 보여주는 것만 읽는다 */

export const PAGE = 25
export const SOON = 60

export const AGREEMENTS: Record<string, { name: string; tone: Tone }> = {
  VALID: { name: '협약 유효', tone: 'good' },
  OPEN: { name: '기한 없음', tone: 'info' },
  SOON: { name: '만료 임박', tone: 'warn' },
  EXPIRED: { name: '협약 만료', tone: 'mute' },
  BEFORE: { name: '협약 시작 전', tone: 'info' },
}

export type Filter = { q: string; sido: string; state: string; sort: string }
/** 줄을 세울 수 있는 열. 현장실습 건수는 볼 수 있는 역할에게만 */
export const sorts = (interns: boolean): Record<string, string> => ({ key: 'company_key collate "C"', name: 'name collate "C"', from: 'agreement_from', to: 'agreement_to', ...(interns && { interns: 'interns', completed: 'completed' }) })
export type Company = { company_key: string; name: string; sido_code: string | null; agreement_from: string | null; agreement_to: string | null; state: string; days_left: number | null; interns?: number; completed?: number }

/** 게시 기준일($1)에 본 협약의 상태. 오늘로 판정하면 나머지 화면과 날짜가 어긋난다 */
const STATE = `case when agreement_from > $1::date then 'BEFORE' when agreement_to is null then 'OPEN' when agreement_to < $1::date then 'EXPIRED' when agreement_to <= $1::date + ${SOON} then 'SOON' else 'VALID' end`
const COMPANY = `(select company_key, name, sido_code, agreement_from, agreement_to, ${STATE} as state, agreement_to - $1::date as days_left from svc.company) c`
// 기한이 없는 협약도 유효하다. '협약 유효'로 찾으면 함께 나온다
const MATCHED = `($2 = '' or strpos(lower(name), lower($2)) > 0 or strpos(lower(company_key), lower($2)) > 0) and ($3 = '' or sido_code = $3) and ($4 = '' or state = $4 or ($4 = 'VALID' and state = 'OPEN'))`

/** 상태마다 몇 곳인지. 찾는 조건과 상관없는 전체 */
export async function summary(db: PoolClient, day: string): Promise<Record<string, number>> {
  const { rows } = await db.query(`select state, count(*)::int as n from ${COMPANY} group by state`, [day])
  return Object.fromEntries(rows.map((r) => [r.state, r.n]))
}

export async function regions(db: PoolClient): Promise<string[]> {
  const { rows } = await db.query('select sido_code from svc.company where sido_code is not null group by sido_code order by sido_code collate "C"')
  return rows.map((r) => r.sido_code)
}

export async function count(db: PoolClient, day: string, filter: Filter): Promise<number> {
  return (await db.query(`select count(*)::int as n from ${COMPANY} where ${MATCHED}`, [day, filter.q, filter.sido, filter.state])).rows[0].n
}

/** 따로 고르지 않으면 기업번호 순서. interns: 현장실습을 볼 수 있는 역할에게만 건수를 붙인다. 볼 수 없는 역할에게 0으로 보여주지 않는다 */
export async function list(db: PoolClient, day: string, filter: Filter, page: number, interns: boolean): Promise<Company[]> {
  const { rows } = await db.query<Company>(
    `select c.*${interns ? ', coalesce(i.interns, 0) as interns, coalesce(i.completed, 0) as completed' : ''} from ${COMPANY}
     ${interns ? `left join (select company_key, count(*)::int as interns, (count(*) filter (where status_code = 'COMPLETED'))::int as completed from svc.internship group by company_key) i using (company_key)` : ''}
     where ${MATCHED} order by ${orderBy(sorts(interns), filter.sort)} company_key collate "C" limit ${PAGE} offset $5`,
    [day, filter.q, filter.sido, filter.state, (page - 1) * PAGE],
  )
  return rows
}

/** 곧 끝나는 협약. 먼저 끝나는 것부터 */
export async function expiring(db: PoolClient, day: string): Promise<Company[]> {
  return (await db.query<Company>(`select * from ${COMPANY} where state = 'SOON' order by agreement_to, company_key collate "C" limit 5`, [day])).rows
}
