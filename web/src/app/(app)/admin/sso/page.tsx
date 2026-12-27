import type { Metadata } from 'next'
import { ActionForm } from '@/components/action-form'
import { PageHead } from '@/components/page-head'
import { Table } from '@/components/table'
import { issuers, universities } from '@/lib/admin'
import { SSO } from '@/lib/roles'
import { addIssuer, editIssuer } from '../actions'
import { open } from '../open'

export const metadata: Metadata = { title: SSO.name }

export default async function SsoSettings() {
  const found = await open(SSO, async (db, user) => ({ list: await issuers(db), universities: await universities(db), demo: user.demo }))
  if (!found) return null
  return (
    <>
      <PageHead title={SSO.name} lead="대학마다 다른 로그인 서버를 이어 줍니다." />
      <section className="section-card" aria-labelledby="list">
        <h2 id="list">등록한 로그인 서버</h2>
        {found.list.length === 0 ? (
          <p className="empty thin">등록한 로그인 서버가 없습니다. 체험 로그인만 쓸 수 있습니다.</p>
        ) : (
          <Table name="등록한 로그인 서버" head={['소속', '발급자', '클라이언트 ID']}>
            {found.list.map((s) => (
              <tr key={s.issuer}>
                <th scope="row">{s.university ?? '플랫폼'}</th>
                <td>{s.issuer}</td>
                <td>{s.client_id}</td>
              </tr>
            ))}
          </Table>
        )}
        {found.list.map((s) => (
          <details key={s.issuer}>
            <summary>
              {s.university ?? '플랫폼'} 바꾸기 <span className="scope">{s.issuer}</span>
            </summary>
            <ActionForm action={editIssuer} submit="저장" disabled={found.demo} label={`${s.issuer} 바꾸기`}>
              <input type="hidden" name="id" value={s.issuer} />
              <label>
                발급자
                <input name="issuer" type="url" defaultValue={s.issuer} maxLength={300} size={40} required />
              </label>
              <label>
                클라이언트 ID
                <input key={s.client_id} name="client" defaultValue={s.client_id} maxLength={100} required />
              </label>
            </ActionForm>
          </details>
        ))}
      </section>
      <section className="section-card" aria-labelledby="add">
        <h2 id="add">새 로그인 서버 등록</h2>
        <ActionForm action={addIssuer} submit="등록" disabled={found.demo} label="새 로그인 서버 등록">
          <label>
            소속
            <select name="university" defaultValue="" required>
              <option value="">고르세요</option>
              <option value="platform">플랫폼</option>
              {found.universities.map((u) => (
                <option key={u.university_id} value={u.university_id}>
                  {u.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            발급자
            <input name="issuer" type="url" maxLength={300} size={40} placeholder="https://" required />
          </label>
          <label>
            클라이언트 ID
            <input name="client" maxLength={100} required />
          </label>
        </ActionForm>
        <p className="help">저장할 때 로그인 서버의 설정을 실제로 읽어 봅니다. 비밀값이 없는 공개 클라이언트(PKCE)만 쓰므로 비밀값은 받지도 저장하지도 않습니다. 계정이 있는 로그인 서버의 발급자는 바꿀 수 없습니다.</p>
      </section>
    </>
  )
}
