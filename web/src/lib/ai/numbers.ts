/** 답변의 숫자가 조회 결과에 있는지 코드로 대조한다. AI의 말은 믿지 않는다 */
type Found = { text: string; sign: string; value: number; unit: string }

/** 글의 숫자. 비율(%)과 차이(%p)는 서로 다른 숫자로 본다. 목록의 번호는 세지 않는다 */
export function numbers(text: string): Found[] {
  const plain = text.normalize('NFKC').replace(/−/g, '-').replace(/퍼센트\s*포인트|%\s*포인트/g, '%p').replace(/퍼센트/g, '%').replace(/^[ \t]*\d+[.)][ \t]/gm, '')
  return [...plain.matchAll(/(?<![\d.])([+-]?)(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?\s*(%p|%)?/gi)].map(([all, sign = '', whole = '', part = '', unit = ''], i, found) => ({
    text: all.trim(),
    // 2026-12-23이나 2024-2026의 가운데 줄은 부호가 아니다
    sign: /[\d년]\s*$/.test(plain.slice(0, found[i]?.index)) ? '' : sign,
    value: Number(whole.replaceAll(',', '') + part),
    unit: unit.toLowerCase(),
  }))
}

/** 조회 결과에 없는 숫자. 답에 부호가 있으면 부호도 같아야 한다 */
export function unsupported(answer: string, sources: string[]): string[] {
  const known = sources.flatMap(numbers)
  const wrong = numbers(answer).filter((n) => !known.some((k) => k.value === n.value && k.unit === n.unit && (!n.sign || (k.sign || '+') === n.sign)))
  return [...new Set(wrong.map((n) => n.text))]
}
