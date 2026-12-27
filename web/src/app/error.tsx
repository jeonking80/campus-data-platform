'use client'

/** 오류의 내용은 화면에 보여주지 않는다. 서버 기록에서 확인한다 */
export default function Failed({ retry }: { error: unknown; retry: () => void }) {
  return (
    <main className="mx-auto grid max-w-xl justify-items-center gap-4 px-5 pt-[22vh] pb-12 text-center">
      <h1>화면을 불러오지 못했습니다</h1>
      <p>데이터베이스에 연결하지 못했거나 잠시 문제가 생겼습니다.</p>
      <button className="button" type="button" onClick={retry}>
        다시 시도
      </button>
    </main>
  )
}
