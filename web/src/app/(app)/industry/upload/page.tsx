import type { Metadata } from 'next'
import Link from 'next/link'
import { ActionForm } from '@/components/action-form'
import { Badge } from '@/components/badge'
import { FileInput } from '@/components/file-input'
import { IndustryNav } from '@/components/industry-nav'
import { PageHead } from '@/components/page-head'
import { Table } from '@/components/table'
import { TipRow } from '@/components/tip'
import { asCurrentUser } from '@/lib/current'
import { checks } from '@/lib/industry'
import example from '@/lib/industry-example.json'
import { FAILURES, REASONS, STATUS, STATUS_TONE, TABLES } from '@/lib/operations'
import { INDUSTRY, OPERATIONS, screens, UPLOAD } from '@/lib/roles'
import { inbox } from '@/lib/upload'
import { submitIndustry } from './actions'

export const metadata: Metadata = { title: UPLOAD.name }

const TERMS = [
  ['입력', '파일에서 읽은 행'],
  ['적재', '검사를 통과해 실적에 넣은 행'],
  ['격리', '잘못이 있어 실적에서 빼고 사유와 함께 따로 둔 행'],
] as const
const count = (n: number | null) => (n === null ? '–' : n.toLocaleString('ko-KR'))

export default async function Upload() {
  const found = await asCurrentUser(async (db, user) => (screens(user.role).includes(INDUSTRY) ? { checks: await checks(db), staff: user.role === 'PROJECT_STAFF', operations: screens(user.role).includes(OPERATIONS) } : null))
  if (!found)
    return (
      <>
        <h1>{UPLOAD.name}</h1>
        <p className="empty">이 화면은 사업단 담당자와 대학 관리자만 볼 수 있습니다.</p>
      </>
    )
  const open = inbox() !== null
  return (
    <>
      <PageHead title={UPLOAD.name} tabs={<IndustryNav />} terms={TERMS} />
      {open && found.staff && (
        <section className="section-card" aria-labelledby="send">
          <div className="card-head">
            <TipRow
              id="send"
              tip="'기업', '활동', '현장실습', '사업목표' 시트가 있는 파일 하나에 전체 실적을 담습니다. 시트나 열 이름이 다르거나 매크로가 있으면 파일 전체를 거부합니다. 없는 학번이나 중복된 기업처럼 잘못된 행은 다음 수집에서 그 행만 격리하고 나머지를 반영합니다."
            >
              <h2 id="send">파일 고르기</h2>
            </TipRow>
          </div>
          <ActionForm action={submitIndustry} submit="올리기" disabled={false} label={UPLOAD.name}>
            <FileInput name="file" label="산학협력 실적 엑셀 (.xlsx, 10MB까지)" />
          </ActionForm>
        </section>
      )}
      {open && !found.staff && <p className="empty">파일은 사업단 담당자가 올립니다.</p>}
      {!open && (
        <>
          <p className="alert">이 주소에서는 파일을 받지 않습니다. 준비한 예시 파일을 실제 검증 코드로 검사한 결과이며, 이 대학의 실적에는 들어 있지 않습니다.</p>
          <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-3.5 lg:grid-cols-2">
            <section className="section-card" aria-labelledby="example">
              <h2 id="example" className="mb-3">
                예시 파일의 검증 결과
              </h2>
              <Table name="예시 파일의 건수" head={['시트', '입력', '적재', '격리']} terms={['입력', '적재', '격리']}>
                {example.tables.map((t) => (
                  <tr key={t.source_table}>
                    <th scope="row">{TABLES[t.source_table]}</th>
                    <td className="number">{t.read_count}</td>
                    <td className="number">{t.valid_count}</td>
                    <td className="number">{t.quarantined_count}</td>
                  </tr>
                ))}
              </Table>
            </section>
            <section className="section-card" aria-labelledby="wrong">
              <h2 id="wrong" className="mb-3">
                예시 파일에서 격리한 행
              </h2>
              <Table name="예시 파일에서 격리한 행" head={['시트', '엑셀의 행', '열', '사유']}>
                {example.items.map((r) => (
                  <tr key={`${r.source_table} ${r.row_no}`}>
                    <th scope="row">{TABLES[r.source_table]}</th>
                    {/* 첫 줄은 열 이름이다 */}
                    <td>{r.row_no + 1}행</td>
                    <td>{r.column_name ?? '–'}</td>
                    <td>{REASONS[r.reason_code]}</td>
                  </tr>
                ))}
              </Table>
            </section>
          </div>
        </>
      )}
      <section className="section-card" aria-labelledby="checks">
        <div className="card-head">
          <TipRow id="checks" tip="새 파일이 없는 날에도 마지막 파일을 그날의 학생 명단으로 다시 검사합니다. 격리한 행과 사유는 대학 관리자가 데이터 운영 화면에서 확인합니다.">
            <h2 id="checks">최근 검사 결과</h2>
          </TipRow>
        </div>
        {found.checks.length ? (
          <Table name="최근 검사 결과" head={['기준일', '결과', '입력', '적재', '격리', '실행 번호']} terms={['입력', '적재', '격리']}>
            {found.checks.map((r) => (
              <tr key={r.run_id}>
                <th scope="row">{found.operations ? <Link href={`${OPERATIONS.href}?day=${r.day}`}>{r.day}</Link> : r.day}</th>
                <td>
                  <Badge tone={STATUS_TONE[r.status] ?? 'mute'}>{STATUS[r.status]}</Badge>
                  {r.error_code && ` (${FAILURES[r.error_code] ?? r.error_code})`}
                </td>
                <td className="number">{count(r.read_count)}</td>
                <td className="number">{count(r.valid_count)}</td>
                <td className="number">{count(r.quarantined_count)}</td>
                <td>{r.run_id}</td>
              </tr>
            ))}
          </Table>
        ) : (
          <p className="empty">아직 검사한 실적 파일이 없습니다.</p>
        )}
      </section>
    </>
  )
}
