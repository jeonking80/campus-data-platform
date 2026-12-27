import type { Metadata } from 'next'
import Link from 'next/link'
import { ActionForm } from '@/components/action-form'
import { Badge } from '@/components/badge'
import { Pager } from '@/components/pager'
import { Table } from '@/components/table'
import { TipRow } from '@/components/tip'
import { accounts, issuers, PAGE, pageNumber, STAFF, STATES } from '@/lib/admin'
import { ACCOUNTS, ROLES, type Role } from '@/lib/roles'
import { ACCOUNT_SEARCH, address, searched } from '@/lib/search'
import { addAccount, searchAccounts } from '../actions'
import { open } from '../open'

export const metadata: Metadata = { title: ACCOUNTS.name }

/** 관리자마다 다루는 계정. 데이터 설계서 10장의 '계정 관리' */
const MANAGED: Partial<Record<Role, Role[]>> = { UNIV_ADMIN: [...STAFF, 'PROFESSOR', 'STUDENT'], PLATFORM_ADMIN: ['UNIV_ADMIN', 'DATA_OPERATOR'] }

export default async function Accounts({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const asked = await searchParams
  const page = pageNumber(asked.page)
  const q = await searched(ACCOUNT_SEARCH)
  const found = await open(ACCOUNTS, async (db, user) => {
    const roles = MANAGED[user.role] ?? []
    const filter = { q, role: roles.find((r) => r === asked.role) ?? '', state: Object.keys(STATES).find((s) => s === asked.state) ?? '' }
    return { user, roles, filter, rows: await accounts(db, filter, page), issuers: await issuers(db) }
  })
  if (!found) return null
  const { user, roles, filter, rows } = found
  const platform = user.role === 'PLATFORM_ADMIN'
  const to = (n: number) => address(ACCOUNTS.href, { role: filter.role, state: filter.state, page: n })
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-3.5 lg:grid-cols-[minmax(0,1fr)_340px]">
      <div className="grid gap-3.5">
        <section className="section-card" aria-label="계정 목록">
          <div className="card-head items-end">
            <h1>{ACCOUNTS.name}</h1>
            <form className="search" action={searchAccounts} role="search">
              <label>
                이름 또는 식별값
                <input key={q} name="q" type="search" defaultValue={q} maxLength={50} autoComplete="off" />
              </label>
              <label>
                역할
                <select key={filter.role} name="role" defaultValue={filter.role}>
                  <option value="">모든 역할</option>
                  {roles.map((r) => (
                    <option key={r} value={r}>
                      {ROLES[r]}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                상태
                <select key={filter.state} name="state" defaultValue={filter.state}>
                  <option value="">모든 상태</option>
                  {Object.entries(STATES).map(([code, name]) => (
                    <option key={code} value={code}>
                      {name}
                    </option>
                  ))}
                </select>
              </label>
              <button className="button primary" type="submit">
                찾기
              </button>
            </form>
          </div>
          {rows.length === 0 ? (
            <p className="empty">조건에 맞는 계정이 없습니다.</p>
          ) : (
            <Table name="계정 목록" head={['이름', ...(platform ? ['소속'] : []), '역할', '사용자 식별값', '상태']}>
              {rows.slice(0, PAGE).map((a) => (
                <tr key={a.user_id}>
                  <th scope="row">
                    <Link href={`${ACCOUNTS.href}/${a.user_id}`} prefetch={false}>
                      {a.display_name || `계정 ${a.user_id}`}
                    </Link>
                    {a.user_id === user.userId && <span className="tag">본인</span>}
                  </th>
                  {platform && <td>{a.university ?? '플랫폼'}</td>}
                  <td>{ROLES[a.role]}</td>
                  <td>{a.subject}</td>
                  <td>
                    <Badge tone={a.is_active ? 'good' : 'crit'}>{a.is_active ? STATES.active : STATES.stopped}</Badge>
                  </td>
                </tr>
              ))}
            </Table>
          )}
        </section>
        <Pager before={page > 1 && to(page - 1)} after={rows.length > PAGE && to(page + 1)} at={`${page}쪽`} />
      </div>
      <section className="section-card stack" aria-labelledby="add">
        <div className="card-head">
          <TipRow
            id="add"
            tip={`사용자 식별값은 로그인 서버가 그 사람에게 붙인 번호(sub)입니다. 로그인 서버의 사용자 화면에서 확인할 수 있습니다. 비밀번호는 로그인 서버에만 있고 여기에서는 다루지 않습니다.${platform ? '' : ' 학생과 교수는 학사의 사람과 이어야 하므로 명단으로 한꺼번에 등록하며, 이 화면에서는 사용을 중지하거나 다시 쓰게 할 수 있습니다.'}`}
          >
            <h2 id="add">새 계정 등록</h2>
          </TipRow>
        </div>
        <ActionForm action={addAccount} submit="등록" disabled={user.demo} label="새 계정 등록">
          {platform ? (
            <label>
              소속과 로그인 서버
              <select name="issuer" defaultValue="" required>
                <option value="">고르세요</option>
                {found.issuers.map((s) => (
                  <option key={s.issuer} value={s.issuer}>
                    {`${s.university ?? '플랫폼'} ${ROLES[s.university ? 'UNIV_ADMIN' : 'DATA_OPERATOR']} (${s.issuer})`}
                  </option>
                ))}
              </select>
            </label>
          ) : (
            <label>
              역할
              <select name="role" defaultValue="" required>
                <option value="">고르세요</option>
                {STAFF.map((r) => (
                  <option key={r} value={r}>
                    {ROLES[r]}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label>
            이름
            <input name="name" maxLength={50} autoComplete="off" required />
          </label>
          <label>
            사용자 식별값
            <input name="subject" maxLength={255} size={38} autoComplete="off" required />
          </label>
        </ActionForm>
      </section>
    </div>
  )
}
