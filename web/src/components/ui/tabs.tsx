'use client'

import { Tabs as Radix } from 'radix-ui'
import type { ReactNode } from 'react'

/** 한자리에 여러 표를 두고 골라 본다. 고르지 않은 것도 문서에는 있어 페이지 안 찾기와 시험이 읽을 수 있다 */
export function TabCard({ label, tabs }: { label: string; tabs: { id: string; name: string; content: ReactNode }[] }) {
  return (
    <Radix.Root defaultValue={tabs[0]?.id} className="section-card" asChild>
      <section aria-label={label}>
        <Radix.List className="subtabs -mx-5 -mt-2 mb-4 px-5" aria-label={label}>
          {tabs.map((t) => (
            <Radix.Trigger key={t.id} value={t.id}>
              {t.name}
            </Radix.Trigger>
          ))}
        </Radix.List>
        {tabs.map((t) => (
          <Radix.Content key={t.id} value={t.id} forceMount className="data-[state=inactive]:hidden">
            {t.content}
          </Radix.Content>
        ))}
      </section>
    </Radix.Root>
  )
}
