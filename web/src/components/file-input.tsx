'use client'

const LIMIT = 10 * 2 ** 20

/** 엑셀 파일을 고르는 칸. 너무 큰 파일은 보내기 전에 알려준다. 서버도 다시 확인한다 */
export function FileInput({ name, label }: { name: string; label: string }) {
  return (
    <label>
      {label}
      <input type="file" name={name} accept=".xlsx" required onChange={(e) => e.target.setCustomValidity((e.target.files?.[0]?.size ?? 0) > LIMIT ? '10MB를 넘는 파일은 올릴 수 없습니다.' : '')} />
    </label>
  )
}
