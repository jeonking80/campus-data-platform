/** 화면의 제목과 한 줄 설명. 오른쪽에는 연도나 기준일을 고르는 줄, 이어지는 화면으로 가는 단추를 둔다. back: 제목 위의 돌아가는 링크 */
export function PageHead({ title, lead, back, children }: { title: React.ReactNode; lead?: React.ReactNode; back?: React.ReactNode; children?: React.ReactNode }) {
  return (
    <div className="page-head">
      <div>
        {back}
        <h1>{title}</h1>
        {lead && <p className="lead">{lead}</p>}
      </div>
      {children}
    </div>
  )
}
