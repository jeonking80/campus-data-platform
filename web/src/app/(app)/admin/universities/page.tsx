import type { Metadata } from 'next'
import { ActionForm } from '@/components/action-form'
import { Table } from '@/components/table'
import { TipRow } from '@/components/tip'
import { universities } from '@/lib/admin'
import { UNIVERSITIES } from '@/lib/roles'
import { SIDO } from '@/lib/students'
import { addUniversity, editUniversity } from '../actions'
import { open } from '../open'

export const metadata: Metadata = { title: UNIVERSITIES.name }

const Region = ({ chosen }: { chosen?: string }) => (
  <label>
    지역
    <select name="sido" defaultValue={chosen ?? ''} required>
      {!chosen && <option value="">고르세요</option>}
      {Object.entries(SIDO).map(([code, name]) => (
        <option key={code} value={code}>
          {name}
        </option>
      ))}
    </select>
  </label>
)

export default async function Universities() {
  const found = await open(UNIVERSITIES, async (db, user) => ({ list: await universities(db), demo: user.demo }))
  if (!found) return null
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-3.5 lg:grid-cols-[minmax(0,1fr)_340px]">
      <section className="section-card" aria-labelledby="list">
        <h1 className="sr-only">{UNIVERSITIES.name}</h1>
        <h2 id="list" className="mb-3">
          등록한 대학
        </h2>
        <Table name="등록한 대학" head={['번호', '코드', '이름', '지역', '로그인 서버']}>
          {found.list.map((u) => (
            <tr key={u.university_id}>
              <td>{u.university_id}</td>
              <td>{u.code}</td>
              <th scope="row">{u.name}</th>
              <td>{SIDO[u.sido_code] ?? u.sido_code}</td>
              <td>{u.issuers ? `${u.issuers}개` : '없음'}</td>
            </tr>
          ))}
        </Table>
        <div className="edits">
          {found.list.map((u) => (
            <details key={u.university_id}>
              <summary className="button small">{u.name} 바꾸기</summary>
              <ActionForm action={editUniversity} submit="저장" disabled={found.demo} label={`${u.name} 바꾸기`}>
                <input type="hidden" name="id" value={u.university_id} />
                <label>
                  이름
                  <input key={u.name} name="name" defaultValue={u.name} maxLength={50} required />
                </label>
                <Region key={u.sido_code} chosen={u.sido_code} />
              </ActionForm>
            </details>
          ))}
        </div>
      </section>
      <section className="section-card stack" aria-labelledby="add">
        <div className="card-head">
          <TipRow id="add" tip="번호와 코드는 데이터 수집 설정과 같아야 하고, 등록한 뒤에는 바꿀 수 없습니다. 대학을 등록하면 SSO 설정과 첫 대학 관리자를 이어서 등록하세요. 지표는 데이터를 수집해 게시한 뒤에 보입니다.">
            <h2 id="add">새 대학 등록</h2>
          </TipRow>
        </div>
        <ActionForm action={addUniversity} submit="등록" disabled={found.demo} label="새 대학 등록">
          <label>
            번호
            <input name="id" inputMode="numeric" pattern="[1-9][0-9]{0,3}" maxLength={4} required />
          </label>
          <label>
            코드
            <input name="code" pattern="[A-Z][A-Z0-9_]+" maxLength={20} placeholder="예: HANBIT" required />
          </label>
          <label>
            이름
            <input name="name" maxLength={50} required />
          </label>
          <Region />
        </ActionForm>
      </section>
    </div>
  )
}
