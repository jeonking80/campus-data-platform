import { redirect } from 'next/navigation'
import { asCurrentUser } from '@/lib/current'
import { sections } from '@/lib/roles'

export default async function Admin() {
  const first = await asCurrentUser(async (_, user) => sections(user.role)[0])
  if (first) redirect(first.href)
  return null // 볼 수 없다는 안내는 layout이 한다
}
