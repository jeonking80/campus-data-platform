'use client'

import { useEffect, useRef } from 'react'

const HOST = '[data-tip], [data-term], [data-hint]'
const GAP = 8

/** 도움말을 띄우는 곳 하나. data-tip은 도움말의 id, data-term은 화면의 말, data-hint는 그대로 보여줄 글이다.
 *  마우스로 가리키거나, 키보드로 초점을 옮기거나, 손가락으로 누르면 뜬다. Esc로 닫는다 */
export function Tips() {
  const shared = useRef<HTMLDivElement>(null)
  useEffect(() => {
    let host: HTMLElement | null = null
    let box: HTMLElement | null = null
    let timer = 0

    const boxOf = (at: HTMLElement): HTMLElement | null => {
      if (at.dataset.tip) return document.getElementById(at.dataset.tip)
      const { term, hint } = at.dataset
      const text = hint ?? [...document.querySelectorAll('.terms dt')].find((dt) => dt.textContent?.split(', ').includes(term ?? ''))?.nextElementSibling?.textContent
      if (!text || !shared.current) return null
      shared.current.textContent = text
      return shared.current
    }
    const place = () => {
      if (!host || !box) return
      const at = (host.querySelector('.tip-mark') ?? host).getBoundingClientRect()
      const { width, height } = box.getBoundingClientRect()
      const [above, below] = [at.top - height - GAP, at.bottom + GAP]
      const up = host.matches('textarea, input, label') ? above >= GAP : below + height > innerHeight - GAP && above >= GAP
      box.style.top = `${up ? above : below}px`
      box.style.left = `${Math.max(GAP, Math.min(at.left + at.width / 2 - width / 2, innerWidth - width - GAP))}px`
    }
    const hide = () => {
      clearTimeout(timer)
      if (box?.isConnected && box.matches(':popover-open')) box.hidePopover()
      host = box = null
    }
    const show = (at: HTMLElement) => {
      clearTimeout(timer)
      if (at === host && box?.matches(':popover-open')) return
      hide()
      const found = boxOf(at)
      if (!found) return
      ;[host, box] = [at, found]
      box.showPopover()
      place()
    }
    const near = (e: Event) => (e.target instanceof Element ? e.target : null)
    const hostOf = (e: Event) => near(e)?.closest<HTMLElement>(HOST) ?? null
    const inside = (e: Event) => !!box && !!near(e) && box.contains(near(e))

    const over = (e: PointerEvent) => {
      if (e.pointerType !== 'mouse') return
      if (inside(e)) return clearTimeout(timer) // 글을 읽거나 고르는 동안에는 닫지 않는다
      const at = hostOf(e)
      clearTimeout(timer)
      if (at === host) return
      timer = window.setTimeout(() => (at ? show(at) : hide()), at ? 180 : 120)
    }
    const focus = (e: FocusEvent) => {
      const at = hostOf(e)
      if (at && near(e)?.matches(':focus-visible, input, textarea, select')) show(at)
    }
    const blur = () => hide()
    const click = (e: MouseEvent) => {
      if (inside(e)) return
      const at = hostOf(e)
      const opener = near(e)?.closest('.tip-mark, .tip-word, [data-term]')
      if (at && opener) show(at)
      else if (!near(e)?.closest('input, textarea, select, label')) hide()
    }
    const key = (e: KeyboardEvent) => e.key === 'Escape' && hide()

    document.addEventListener('pointerover', over)
    document.addEventListener('focusin', focus)
    document.addEventListener('focusout', blur)
    document.addEventListener('click', click)
    document.addEventListener('keydown', key)
    document.addEventListener('input', hide)
    window.addEventListener('scroll', place, true)
    window.addEventListener('resize', place)
    return () => {
      hide()
      document.removeEventListener('pointerover', over)
      document.removeEventListener('focusin', focus)
      document.removeEventListener('focusout', blur)
      document.removeEventListener('click', click)
      document.removeEventListener('keydown', key)
      document.removeEventListener('input', hide)
      window.removeEventListener('scroll', place, true)
      window.removeEventListener('resize', place)
    }
  }, [])
  return <div className="tip-box" ref={shared} role="tooltip" popover="manual" />
}
