import type { Metadata } from 'next'
import Form from 'next/form'
import { moment } from '@/components/change-table'
import { Pager } from '@/components/pager'
import { Table } from '@/components/table'
import { TipRow } from '@/components/tip'
import { accesses, PAGE, pageNumber, RESOURCES } from '@/lib/admin'
import { ACCESS, ROLES } from '@/lib/roles'
import { address } from '@/lib/search'
import { isKey } from '@/lib/students'
import { open } from '../open'

export const metadata: Metadata = { title: ACCESS.name }

const DAYS = 30
const VIEWERS = ['STUDENT', 'PROFESSOR', 'CAREER_STAFF', 'PROJECT_STAFF'] as const
const today = (back = 0) => new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Seoul' }).format(Date.now() - back * 86_400_000)
const isDay = (text: unknown): text is string => typeof text === 'string' && /^20\d\d-\d\d-\d\d$/.test(text) && !Number.isNaN(Date.parse(text)) && new Date(text).toISOString().startsWith(text)

export default async function AccessLog({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const asked = await searchParams
  const student = typeof asked.student === 'string' ? asked.student.trim() : ''
  const filter = {
    from: isDay(asked.from) ? asked.from : today(DAYS - 1),
    to: isDay(asked.to) ? asked.to : today(),
    role: VIEWERS.find((r) => r === asked.role) ?? '',
    resource: Object.keys(RESOURCES).find((r) => r === asked.resource) ?? '',
    student,
  }
  const mistake = student !== '' && !isKey(student)
  const page = pageNumber(asked.page)
  const rows = await open(ACCESS, async (db) => (mistake ? [] : accesses(db, filter, page)))
  if (!rows) return null
  return (
    <>
      <section className="section-card" aria-label={ACCESS.name}>
        <div className="card-head items-end">
          <TipRow
            id="access"
            tip="학생의 상세를 열거나 엑셀로 내려받은 기록입니다. 대학 관리자는 학생의 이름을 볼 수 없으므로 가명 키로 표시합니다. 가명 키로 찾으면 그 학생이 들어 있는 내려받기도 나옵니다. 기록은 고치거나 지울 수 없고 2년 동안 보관합니다. 체험 계정의 접속 주소는 남기지 않습니다."
          >
            <h1>{ACCESS.name}</h1>
          </TipRow>
          <Form className="search" action={ACCESS.href} role="search" scroll={false}>
            <label>
              시작일
              <input name="from" type="date" defaultValue={filter.from} />
            </label>
            <label>
              종료일
              <input name="to" type="date" defaultValue={filter.to} />
            </label>
            <label>
              역할
              <select name="role" defaultValue={filter.role}>
                <option value="">모든 역할</option>
                {VIEWERS.map((r) => (
                  <option key={r} value={r}>
                    {ROLES[r]}
                  </option>
                ))}
              </select>
            </label>
            <label>
              한 일
              <select name="resource" defaultValue={filter.resource}>
                <option value="">모두</option>
                {Object.entries(RESOURCES).map(([code, name]) => (
                  <option key={code} value={code}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              학생의 가명 키
              <input name="student" defaultValue={student} maxLength={36} size={30} />
            </label>
            <button className="button primary" type="submit">
              찾기
            </button>
          </Form>
        </div>
        {rows.length === 0 ? (
          <p className="empty">{mistake ? '가명 키의 모양이 아닙니다.' : '조건에 맞는 기록이 없습니다.'}</p>
        ) : (
          <Table name={ACCESS.name} head={['시각', '사용자', '역할', '한 일', '학생', '접속 주소']}>
            {rows.slice(0, PAGE).map((a) => (
              <tr key={`${a.accessed_at.getTime()} ${a.user_id} ${a.resource} ${a.student_key}`}>
                <td>{moment.format(a.accessed_at)}</td>
                <th scope="row">{a.display_name || `계정 ${a.user_id}`}</th>
                <td>{ROLES[a.role]}</td>
                <td>{RESOURCES[a.resource] ?? a.resource}</td>
                <td>{a.students === 1 ? a.student_key : `${a.students.toLocaleString('ko-KR')}명`}</td>
                <td>{a.client_ip ?? '–'}</td>
              </tr>
            ))}
          </Table>
        )}
      </section>
      <Pager before={page > 1 && address(ACCESS.href, { ...filter, page: page - 1 })} after={rows.length > PAGE && address(ACCESS.href, { ...filter, page: page + 1 })} at={`${page}쪽`} />
    </>
  )
}
