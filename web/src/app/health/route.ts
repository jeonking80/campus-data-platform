/**
 * 컨테이너가 요청을 받을 수 있는지 본다. 로드 밸런서가 주기적으로 부른다.
 * DB는 보지 않는다. DB가 잠깐 멈췄을 때 멀쩡한 화면 서버까지 모두 내렸다 다시 띄우게 되기 때문이다.
 */
export const dynamic = 'force-dynamic'

export const GET = () => new Response('ok', { headers: { 'cache-control': 'no-store' } })
