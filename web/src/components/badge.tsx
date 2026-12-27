/** 상태의 색. good 끝났거나 좋음, info 진행, warn 주의, crit 실패, mute 그 밖. 색만으로 알리지 않도록 글자가 늘 있다 */
export type Tone = 'good' | 'info' | 'warn' | 'crit' | 'mute'

/** term: 가리키면 화면의 '표시 기준'에서 뜻을 찾아 보여준다 */
export const Badge = ({ tone, term, children }: { tone: Tone; term?: string; children: React.ReactNode }) => (
  <span className={`badge ${tone}`} data-term={term}>
    {children}
  </span>
)
