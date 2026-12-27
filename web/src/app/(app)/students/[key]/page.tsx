import type { Metadata } from 'next'
import { notFound } from 'next/navigation'
import { Badge } from '@/components/badge'
import { PageHead } from '@/components/page-head'
import { Table } from '@/components/table'
import { asCurrentUser } from '@/lib/current'
import { release } from '@/lib/dashboard'
import { MINE, screens, STUDENTS } from '@/lib/roles'
import { detail, grade, OUTCOMES, PROGRESS, PROGRESS_TONE, SIDO, STATUS, STATUS_TONE, seesScores } from '@/lib/students'

// 이름을 넣으면 방문 기록에 남는다
export const metadata: Metadata = { title: '학생 상세' }

const day = new Intl.DateTimeFormat('ko-KR', { dateStyle: 'medium', timeZone: 'Asia/Seoul' })

export default async function StudentDetail({ params }: { params: Promise<{ key: string }> }) {
  const { key } = await params
  const found = await asCurrentUser(async (db, user) => ({ user, data: await detail(db, user.role, key), status: await release(db) }), 'log')
  if (!found.data) notFound()
  const { student, employment, internships, programs, courses, lms } = found.data
  const mine = screens(found.user.role).includes(MINE)
  const scores = seesScores(found.user.role)
  const earned = courses?.reduce((n, c) => n + (c.is_passed ? Number(c.credits) : 0), 0)
  return (
    <>
      <PageHead back={mine ? undefined : { href: '/students', name: '학생 목록' }} title={student.full_name ?? '이름 없음'} tip="이 화면을 열면 누가 언제 누구의 정보를 보았는지 열람 기록에 남습니다." release={found.status} />
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-3.5 lg:grid-cols-[minmax(0,5fr)_minmax(0,8fr)]">
        <div className="grid gap-3.5 lg:sticky lg:top-4">
          <Section id="school" title="학사 정보">
            <Facts
              rows={[
                ['학번', student.student_no],
                [
                  '학적 상태',
                  <Badge key="s" tone={STATUS_TONE[student.status_code] ?? 'mute'}>
                    {STATUS[student.status_code] ?? student.status_code}
                  </Badge>,
                ],
                ['학과', `${student.department} (${student.college})`, true],
                ['학년', grade(student)],
                ['입학연도', `${student.admission_year}년`],
                ['졸업일', student.graduated_on],
                ['전화', student.phone],
                // 길어도 낱말 가운데서 끊기지 않게 한 줄을 다 쓰고, 그래도 넘치면 @ 앞에서만 나눈다
                ['이메일', student.email?.split(/(?=@)/).flatMap((part, i) => (i ? [<wbr key={i} />, part] : [part])), true],
              ]}
            />
          </Section>
          <Section id="employment" title="취업 정보" empty={!employment && '졸업자가 아니어서 취업 조사 대상이 아닙니다.'}>
            <Facts
              rows={[
                ['조사연도', employment && `${employment.survey_year}년`],
                ['졸업 후 상태', employment && (OUTCOMES[employment.outcome_code] ?? employment.outcome_code)],
                ['직장', employment?.company_name, true],
                ['소재지', employment?.outcome_code.startsWith('EMP_') && (SIDO[employment.work_sido_code] ?? '소재지 미상')],
                ['취업일', employment?.employed_on],
              ]}
            />
          </Section>
        </div>
        <div className="grid grid-cols-[minmax(0,1fr)] gap-3.5">
          {courses && (
            <Section id="courses" title="교과목 이수" note={courses.length ? `이수 ${earned}학점` : undefined} empty={!courses.length && '이수한 교과목이 없습니다.'}>
              <Table name="교과목 이수" head={['교과목', '학기', '학점', '이수', ...(scores ? ['점수', '등급'] : [])]}>
                {courses.map((c) => (
                  <tr key={c.grade_id}>
                    <th scope="row">{c.course_name}</th>
                    <td>{`${c.year}년 ${c.term}학기`}</td>
                    <td className="number">{Number(c.credits)}</td>
                    <td>
                      <Badge tone={c.is_passed ? 'good' : 'warn'}>{c.is_passed ? '이수' : '미이수'}</Badge>
                    </td>
                    {scores && (
                      <>
                        <td className="number">{c.raw_score === null ? '–' : Number(c.raw_score)}</td>
                        <td>{c.letter_grade ?? '–'}</td>
                      </>
                    )}
                  </tr>
                ))}
              </Table>
            </Section>
          )}
          {lms && (
            <Section id="lms" title="LMS 이수" empty={!lms.length && 'LMS 수강 내역이 없습니다.'}>
              <Table name="LMS 이수" head={['과정', '상태', '진도', '이수일']}>
                {lms.map((l) => (
                  <tr key={l.enrollment_id}>
                    <th scope="row">{l.course_name}</th>
                    <td>
                      <State code={l.status_code} />
                    </td>
                    <td className="number">{Number(l.progress_pct)}%</td>
                    <td>{l.completed_at ? day.format(l.completed_at) : '–'}</td>
                  </tr>
                ))}
              </Table>
            </Section>
          )}
          <Section id="internships" title="현장실습" empty={!internships.length && '현장실습 참여 내역이 없습니다.'}>
            <Table name="현장실습" head={['기업', '학년도', '기간', '상태']}>
              {internships.map((i) => (
                <tr key={i.internship_id}>
                  <th scope="row">{i.company}</th>
                  <td>{i.year}년</td>
                  <td>{`${i.started_on} ~ ${i.ended_on}`}</td>
                  <td>
                    <State code={i.status_code} />
                  </td>
                </tr>
              ))}
            </Table>
          </Section>
          <Section id="programs" title="비교과 프로그램" empty={!programs.length && '비교과 참여 내역이 없습니다.'}>
            <Table name="비교과 프로그램" head={['프로그램', '학년도', '상태']}>
              {programs.map((p) => (
                <tr key={p.participation_id}>
                  <th scope="row">{p.program_name}</th>
                  <td>{p.year}년</td>
                  <td>
                    <State code={p.status_code} />
                  </td>
                </tr>
              ))}
            </Table>
          </Section>
        </div>
      </div>
    </>
  )
}

const State = ({ code }: { code: string }) => <Badge tone={PROGRESS_TONE[code] ?? 'mute'}>{PROGRESS[code] ?? code}</Badge>

function Section({ id, title, note, empty, children }: { id: string; title: string; note?: string; empty?: string | false; children: React.ReactNode }) {
  return (
    <section className="section-card" aria-labelledby={id}>
      <h2 id={id} className="mb-3">
        {title} {note && <span className="scope">{note}</span>}
      </h2>
      {empty ? <p className="empty thin">{empty}</p> : children}
    </section>
  )
}

/** 값이 없는 항목은 '–'. whole: 한 줄을 다 쓰는 항목 */
function Facts({ rows }: { rows: [name: string, value: React.ReactNode, whole?: boolean][] }) {
  return (
    <dl className="facts pairs">
      {rows.map(([name, value, whole]) => (
        <div key={name} className={whole ? 'whole' : undefined}>
          <dt>{name}</dt>
          <dd>{value || '–'}</dd>
        </div>
      ))}
    </dl>
  )
}
