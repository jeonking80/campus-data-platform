'use client'

import { type ReactNode, useActionState } from 'react'
import type { Result } from '@/app/(app)/admin/actions'

/** 저장한 결과를 아래에 알리는 양식. 거부되면 적은 값을 그대로 둔다 */
export function ActionForm({ action, submit, disabled, label, children }: { action: (before: Result, form: FormData) => Promise<Result>; submit: string; disabled: boolean; label: string; children?: ReactNode }) {
  const [result, run, pending] = useActionState(action, null)
  return (
    // 리액트는 저장이 끝나면 양식을 비운다
    <form action={run} aria-label={label} onReset={(e) => !result?.ok && e.preventDefault()}>
      <fieldset className="search" disabled={disabled || pending}>
        {children}
        <button className="button" type="submit">
          {submit}
        </button>
      </fieldset>
      <p className={result && !result.ok ? 'result bad' : 'result'} role="status">
        {result?.message}
      </p>
    </form>
  )
}
