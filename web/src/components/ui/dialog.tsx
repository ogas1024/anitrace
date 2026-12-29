import * as React from 'react'
import { Icon } from '@/components/Icon'
import { cn } from '@/lib/utils'

interface DialogProps {
  open: boolean
  onClose: () => void
  title: string
  description?: string
  children: React.ReactNode
  className?: string
}

export function Dialog({ open, onClose, title, description, children, className }: DialogProps) {
  const ref = React.useRef<HTMLDialogElement>(null)

  React.useEffect(() => {
    const el = ref.current
    if (!el) return
    if (open && !el.open) {
      if (typeof el.showModal === 'function') {
        el.showModal()
      } else {
        el.setAttribute('open', '')
      }
    } else if (!open && el.open) {
      if (typeof el.close === 'function') {
        el.close()
      } else {
        el.removeAttribute('open')
      }
    }
  }, [open])

  if (!open) return null

  return (
    <dialog
      ref={ref}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault()
        onClose()
      }}
      onClick={(e) => {
        if (e.target === ref.current) {
          onClose()
        }
      }}
      className={cn(
        'm-auto w-[min(640px,calc(100vw-1.5rem))] max-h-[86dvh] overflow-hidden rounded-2xl border border-[var(--line-strong)] bg-[var(--panel)] p-0 text-[var(--fg)] shadow-2xl backdrop:bg-black/60 backdrop:backdrop-blur-xs',
        className,
      )}
    >
      <div className="flex items-start justify-between gap-4 border-b border-[var(--line)] px-5 py-4">
        <div className="min-w-0">
          <h2 className="text-base font-semibold text-[var(--fg)]">{title}</h2>
          {description ? <p className="mt-1 text-xs text-[var(--muted)]">{description}</p> : null}
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="关闭对话框"
          className="grid h-9 w-9 shrink-0 place-items-center rounded-full text-[var(--muted)] hover:bg-[var(--line)] hover:text-[var(--fg)] cursor-pointer"
        >
          <Icon name="close" size={18} />
        </button>
      </div>
      <div className="max-h-[calc(86dvh-4.75rem)] overflow-y-auto px-5 py-4">{children}</div>
    </dialog>
  )
}
