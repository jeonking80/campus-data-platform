import type { ReactNode } from 'react'
import { Tabs } from '@/components/tabs'
import { asCurrentUser } from '@/lib/current'
import { ADMIN, sections } from '@/lib/roles'

export default async function AdminLayout({ children }: { children: ReactNode }) {
  const { screens, demo } = await asCurrentUser(async (_, user) => ({ screens: sections(user.role), demo: user.demo }))
  if (!screens.length)
    return (
      <>
        <h1>{ADMIN.name}</h1>
        <p className="empty">이 화면은 대학 관리자와 플랫폼 관리자만 볼 수 있습니다.</p>
      </>
    )
  return (
    <>
      <Tabs name={ADMIN.name} screens={screens} />
      {demo && <p className="alert">체험 계정으로는 볼 수만 있습니다. 여러 사람이 함께 쓰는 계정이라 등록하거나 바꾸는 단추는 꺼 두었습니다.</p>}
      {children}
    </>
  )
}
