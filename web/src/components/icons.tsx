/** 화면에서 쓰는 그림. 외부 글꼴이나 라이브러리 없이 직접 그린다. 뜻은 늘 옆의 글자가 전한다 */
const PATHS = {
  dashboard: 'M4 4h7v9H4zM13 4h7v5h-7zM13 11h7v9h-7zM4 15h7v5H4z',
  industry: 'M4 21V8l8-5 8 5v13M9 21v-6h6v6M9 10h.01M15 10h.01M2 21h20',
  operations: 'M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3zM4 6v6c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6',
  students: 'M2 9l10-5 10 5-10 5zM6 11.5V17c0 1.4 2.7 3 6 3s6-1.6 6-3v-5.5M22 9v6',
  ai: 'M12 3l2.1 5.4L19.5 10.5l-5.4 2.1L12 18l-2.1-5.4L4.5 10.5l5.4-2.1zM19 15.5l.9 2.1 2.1.9-2.1.9-.9 2.1-.9-2.1-2.1-.9 2.1-.9z',
  admin: 'M4 7h9M17 7h3M4 17h3M11 17h9M13 7a2 2 0 1 0 4 0 2 2 0 1 0-4 0M7 17a2 2 0 1 0 4 0 2 2 0 1 0-4 0',
  user: 'M8 8a4 4 0 1 0 8 0 4 4 0 1 0-8 0M4 21c0-4 3.6-6 8-6s8 2 8 6',
  logout: 'M9 4H5v16h4M15 8l4 4-4 4M19 12H9',
} as const

export type IconName = keyof typeof PATHS

export function Icon({ name }: { name: IconName }) {
  return (
    <svg className="icon" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  )
}

/** 브랜드 표시. src/app/icon.svg와 같은 막대 세 개를 방패에 담았다 */
export function Emblem({ size = 40 }: { size?: number }) {
  return (
    <svg className="emblem" viewBox="0 0 40 40" width={size} height={size} aria-hidden="true">
      <path d="M20 1.5 36 6v14c0 9.5-6.6 15.6-16 18.5C10.6 35.6 4 29.5 4 20V6z" fill="#2563eb" />
      <path d="M20 1.5 36 6v14c0 9.5-6.6 15.6-16 18.5z" fill="#1d4ed8" />
      <path d="M13 26v-6M20 26V12M27 26V16" stroke="#fff" strokeWidth="4" strokeLinecap="round" />
    </svg>
  )
}
