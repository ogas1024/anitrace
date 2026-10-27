import type { KeyboardEvent } from 'react'

export function trapDialogFocus(event: KeyboardEvent<HTMLDialogElement>) {
  // Nested Base UI popups own their keyboard interaction before the dialog does.
  if (event.defaultPrevented || (event.target instanceof Element && event.target.closest('.ui-select-popup'))) return
  if (event.key !== 'Tab') return
  const controls = [...event.currentTarget.querySelectorAll<HTMLElement>('button, a[href], input, select, textarea, summary, [tabindex]')]
    .filter(element => element.tabIndex >= 0 && !element.matches(':disabled') && element.getClientRects().length > 0)
  const first = controls[0]
  const last = controls.at(-1)
  if (!first || !last) { event.preventDefault(); return }
  const active = event.currentTarget.ownerDocument.activeElement
  if ((event.shiftKey && active === first) || (!event.shiftKey && active === last) || !controls.includes(active as HTMLElement)) {
    event.preventDefault()
    const target = event.shiftKey ? last : first
    target.focus()
  }
}
