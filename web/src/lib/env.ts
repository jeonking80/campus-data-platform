/** 서버에서만 읽는 설정. 없으면 어떤 항목이 없는지만 알린다 */
export function setting(name: 'DATABASE_URL' | 'SESSION_SECRET' | 'APP_URL'): string {
  const value = process.env[name]
  if (!value) throw new Error(`환경 변수 ${name}이 없습니다. README의 '화면 실행'을 확인하세요`)
  if (name === 'SESSION_SECRET' && value.length < 32) throw new Error('SESSION_SECRET은 32자 이상이어야 합니다')
  return value
}
