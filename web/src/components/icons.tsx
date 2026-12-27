/** 브랜드 표시. src/app/icon.svg와 같은 막대 세 개를 방패에 담았다. 나머지 그림은 lucide-react를 쓴다 */
export function Emblem({ size = 40 }: { size?: number }) {
  return (
    <svg className="flex-none" viewBox="0 0 40 40" width={size} height={size} aria-hidden="true">
      <path d="M20 1.5 36 6v14c0 9.5-6.6 15.6-16 18.5C10.6 35.6 4 29.5 4 20V6z" fill="#2f6bff" />
      <path d="M20 1.5 36 6v14c0 9.5-6.6 15.6-16 18.5z" fill="#1f55e0" />
      <path d="M13 26v-6M20 26V12M27 26V16" stroke="#fff" strokeWidth="4" strokeLinecap="round" />
    </svg>
  )
}
