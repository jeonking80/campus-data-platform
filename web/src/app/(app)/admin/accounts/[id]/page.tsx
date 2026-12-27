import type { Metadata } from 'next'
import { notFound } from 'next/navigation'
import { ActionForm } from '@/components/action-form'
import { Badge } from '@/components/badge'
import { ChangeTable } from '@/components/change-table'
import { PageHead } from '@/components/page-head'
import { TipRow } from '@/components/tip'
import { account, changes, PAGE, STAFF, STATES } from '@/lib/admin'
import { ACCOUNTS, ROLES } from '@/lib/roles'
import { changeRole, renameAccount, setActive } from '../../actions'
import { open } from '../../open'

export const metadata: Metadata = { title: '계정 상세' }

export default async function AccountDetail({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params
  const number = /^[1-9]\d{0,8}$/.test(id) ? Number(id) : 0
  const found = await open(ACCOUNTS, async (db, user) => ({ user, account: await account(db, number), changes: await changes(db, 1, number) }))
  if (!found) return null
  if (!found.account) notFound()
  const { user, account: a } = found
  const own = a.user_id === user.userId
  const key = <input type="hidden" name="id" value={a.user_id} />
  return (
    <>
      <PageHead back={{ href: ACCOUNTS.href, name: '계정 목록' }} title={a.display_name || `계정 ${a.user_id}`} />
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-3.5 lg:grid-cols-[minmax(0,1fr)_340px]">
        <dl className="facts pairs card">
          {[
            ['계정 번호', a.user_id],
            ['소속', a.university ?? '플랫폼'],
            ['역할', ROLES[a.role]],
            [
              '상태',
              <Badge key="s" tone={a.is_active ? 'good' : 'crit'}>
                {a.is_active ? STATES.active : STATES.stopped}
              </Badge>,
            ],
            ['로그인 서버', a.issuer],
            ['사용자 식별값', a.subject],
          ].map(([name, value]) => (
            <div key={String(name)} className={name === '로그인 서버' || name === '사용자 식별값' ? 'whole wrap-anywhere' : undefined}>
              <dt>{name}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
        <section className="section-card stack" aria-labelledby="edit">
          <div className="card-head">
            <TipRow id="edit" tip="역할은 다음 화면부터 바로 적용됩니다. 사용을 중지하면 로그인해 있던 곳에서도 바로 막히고, 다시 쓰게 해도 새로 로그인해야 합니다.">
              <h2 id="edit">바꾸기</h2>
            </TipRow>
          </div>
          {own ? (
            <p className="empty thin">자신의 계정은 바꿀 수 없습니다. 다른 관리자에게 요청하세요.</p>
          ) : (
            <div className="forms">
              <ActionForm action={renameAccount} submit="이름 저장" disabled={user.demo} label="이름 바꾸기">
                {key}
                <label>
                  이름
                  <input key={a.display_name} name="name" defaultValue={a.display_name} maxLength={50} autoComplete="off" required />
                </label>
              </ActionForm>
              {user.role === 'UNIV_ADMIN' && !a.person && (
                <ActionForm action={changeRole} submit="역할 저장" disabled={user.demo} label="역할 바꾸기">
                  {key}
                  <label>
                    역할
                    <select key={a.role} name="role" defaultValue={a.role}>
                      {STAFF.map((r) => (
                        <option key={r} value={r}>
                          {ROLES[r]}
                        </option>
                      ))}
                    </select>
                  </label>
                </ActionForm>
              )}
              <ActionForm action={setActive} submit={a.is_active ? '사용 중지' : '다시 사용'} disabled={user.demo} label="상태 바꾸기">
                {key}
                <input type="hidden" name="active" value={String(!a.is_active)} />
              </ActionForm>
            </div>
          )}
        </section>
      </div>
      <section className="section-card" aria-labelledby="history">
        <h2 id="history" className="mb-3">
          이 계정의 변경 이력
        </h2>
        {found.changes.length === 0 ? <p className="empty thin">남아 있는 이력이 없습니다.</p> : <ChangeTable name="이 계정의 변경 이력" rows={found.changes.slice(0, PAGE)} />}
      </section>
    </>
  )
}
