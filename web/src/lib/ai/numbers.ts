/** 답변의 숫자가 조회 결과에 있는지 코드로 대조한다. AI의 말은 믿지 않는다 */
type Found = { text: string; sign: string; value: number; unit: string }

// 날짜는 통째로 하나로 읽는다. 나누어 읽으면 기준일의 12와 26이 '12명', '26개'의 근거가 된다
const DATE = /(?<!\d)(\d{4})(?:-(\d{1,2})-(\d{1,2})(?!\d)|년\s*(\d{1,2})월\s*(\d{1,2})일)/g

const MINUS = /[−–]/g

/** 글의 숫자. 비율(%)과 차이(%p)는 서로 다른 숫자로 본다. 목록의 번호는 세지 않는다 */
export function numbers(text: string): Found[] {
  const plain = text.normalize('NFKC').replace(MINUS, '-').replace(/퍼센트\s*포인트|%\s*포인트/g, '%p').replace(/퍼센트/g, '%').replace(/^[ \t]*\d+[.)][ \t]/gm, '')
  const dates = [...plain.matchAll(DATE)].map(([text, year, m1, d1, m2, d2]) => ({ text, sign: '', value: Number(year) * 10000 + Number(m1 ?? m2) * 100 + Number(d1 ?? d2), unit: 'date' }))
  const rest = plain.replace(DATE, '□')
  const others = [...rest.matchAll(/(?<![\d.])([+-]?)(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?\s*(%p|%)?/gi)].map(([all, sign = '', whole = '', part = '', unit = ''], i, found) => ({
    text: all.trim(),
    // 2024-2026이나 2024년-2026년처럼 붙여 쓴 가운데 줄은 부호가 아니다
    sign: /[\d년]$/.test(rest.slice(0, found[i]?.index)) ? '' : sign,
    value: Number(whole.replaceAll(',', '') + part),
    unit: unit.toLowerCase(),
  }))
  return [...dates, ...others]
}

/** 조회 결과에 없는 숫자. 답에 부호가 있으면 부호도 같아야 한다 */
export function unsupported(answer: string, sources: string[]): string[] {
  const known = sources.flatMap(numbers)
  const wrong = numbers(answer).filter((n) => !known.some((k) => k.value === n.value && k.unit === n.unit && (!n.sign || (k.sign || '+') === n.sign)))
  return [...new Set(wrong.map((n) => n.text))]
}

/** 소리로 읽을 글. 줄마다 하나. 목소리가 빠뜨리거나 다르게 읽는 부호와 단위를 말로 풀고, 숫자는 바꾸지 않는다 */
export function spoken(text: string): string[] {
  return text
    .normalize('NFKC')
    .replace(MINUS, '-')
    .replace(DATE, (_, year, m1, d1, m2, d2) => `${year}년 ${Number(m1 ?? m2)}월 ${Number(d1 ?? d2)}일`)
    .replace(/([\d년%])-(?=\d)/g, '$1에서 ')
    .replace(/(?<![\d.])[+-](?=\d)/g, (sign) => (sign === '+' ? '플러스 ' : '마이너스 '))
    .replace(/\s*%(p|\s*포인트)/gi, ' 퍼센트포인트')
    .replace(/\s*%/g, ' 퍼센트')
    .split('\n')
    .map((line) => line.replace(/^\s*-\s+/, '').trim())
    .filter(Boolean)
}
