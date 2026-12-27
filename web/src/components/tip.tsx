import { CircleHelp } from 'lucide-react'
import type { ReactNode } from 'react'

/** 도움말의 내용. 닫혀 있을 때는 보이지 않고, data-tip에 이 id를 적은 곳을 가리키면 그 옆에 뜬다 */
export const TipBox = ({ id, children }: { id: string; children: ReactNode }) => (
  <div className="help tip-box" id={id} role="tooltip" popover="manual">
    {children}
  </div>
)

/** 제목과 그 옆의 물음표. 제목이나 물음표를 가리키면 설명이 뜬다 */
export function TipRow({ id, tip, children }: { id: string; tip?: ReactNode; children: ReactNode }) {
  if (!tip) return children
  return (
    <div className="tip-row" data-tip={`${id}-tip`}>
      {children}
      <button type="button" className="tip-mark" aria-label="도움말" aria-describedby={`${id}-tip`}>
        <CircleHelp size={15} aria-hidden="true" />
      </button>
      <TipBox id={`${id}-tip`}>{tip}</TipBox>
    </div>
  )
}

/** 화면에 나오는 말의 뜻. 단추로 모두 볼 수 있고, data-term을 적은 말을 가리키면 그 말의 뜻만 뜬다 */
export function Terms({ items }: { items: readonly (readonly [name: string, meaning: string])[] }) {
  return (
    <>
      <button type="button" className="tip-word" data-tip="terms" aria-describedby="terms">
        <CircleHelp size={15} aria-hidden="true" />
        표시 기준
      </button>
      <TipBox id="terms">
        <dl className="terms">
          {items.map(([name, meaning]) => (
            <div key={name} className="contents">
              <dt>{name}</dt>
              <dd>{meaning}</dd>
            </div>
          ))}
        </dl>
      </TipBox>
    </>
  )
}
