/** 오른쪽으로 맞추는 열 */
export const NUMBERS = new Set(['입력', '적재', '격리', '다시 읽은 중복', '이전 격리', '걸린 시간', '건수', '학점', '점수', '진도', '목표', '실적', '달성률', '현장실습 건수', '수료 건수'])

export function Table({ name, head, children }: { name: string; head: string[]; children: React.ReactNode }) {
  return (
    <div className="scroll" tabIndex={0} role="region" aria-label={`${name} 표`}>
      <table>
        <thead>
          <tr>
            {head.map((h) => (
              <th key={h} scope="col" className={NUMBERS.has(h) ? 'number' : undefined}>
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  )
}
