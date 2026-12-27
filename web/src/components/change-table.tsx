import { type Change, describe } from '@/lib/admin'
import { ROLES } from '@/lib/roles'
import { Badge } from './badge'
import { Table } from './table'

export const moment = new Intl.DateTimeFormat('ko-KR', { year: 'numeric', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23', timeZone: 'Asia/Seoul' })

const TARGETS = { university: '대학', sso_config: 'SSO 설정', user_account: '계정' }
const ACTIONS = { INSERT: '등록', UPDATE: '변경', DELETE: '삭제' }

export function ChangeTable({ name, rows }: { name: string; rows: Change[] }) {
  return (
    <Table name={name} head={['시각', '바꾼 사람', '접속 주소', '대상', '한 일', '내용']}>
      {rows.map((c) => (
        <tr key={c.change_id}>
          <td>{moment.format(c.changed_at)}</td>
          <td>{c.user_id === null ? '설치 작업' : `${c.by || `계정 ${c.user_id}`} (${c.role && ROLES[c.role]})`}</td>
          <td>{c.client_ip ?? '–'}</td>
          <th scope="row">
            {TARGETS[c.target]} {c.target === 'user_account' || !c.name ? c.target_key : ''} {c.name}
          </th>
          <td>
            <Badge tone={({ INSERT: 'good', UPDATE: 'info', DELETE: 'crit' } as const)[c.action]}>{ACTIONS[c.action]}</Badge>
          </td>
          <td className="wide">
            <ul className="plain-list">
              {describe(c).map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          </td>
        </tr>
      ))}
    </Table>
  )
}
