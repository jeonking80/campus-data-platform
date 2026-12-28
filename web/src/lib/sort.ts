/** 목록의 차례. 주소로 받은 sort는 정해 둔 열의 이름일 때만 쓰고, 받은 글자를 문장에 넣지 않는다. 앞에 -를 붙이면 거꾸로 */
export const sortOf = (columns: Record<string, string>, asked: unknown) => Object.keys(columns).flatMap((c) => [c, `-${c}`]).find((c) => c === asked) ?? ''
export function orderBy(columns: Record<string, string>, asked: string): string {
  const sort = sortOf(columns, asked)
  return sort && `${columns[sort.replace('-', '')]} ${sort.startsWith('-') ? 'desc' : 'asc'} nulls last,`
}

/** 열의 이름을 누르면 갈 주소. first: 처음 눌렀을 때의 차례. 건수는 많은 것부터 보여준다 */
export function sortLink(now: string, to: (sort: string) => string, key: string, first = key): { href: string; sorted?: 'ascending' | 'descending' } {
  const next = now === first ? (first === key ? `-${key}` : key) : first
  return { href: to(next), sorted: now.replace('-', '') !== key ? undefined : now.startsWith('-') ? 'descending' : 'ascending' }
}
