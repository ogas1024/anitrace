import * as React from 'react'
import { Icon } from '@/components/Icon'
import { cn } from '@/lib/utils'

type ToastTone = 'info' | 'success' | 'error'

interface ToastItem {
  id: number
  message: string
  tone: ToastTone
}

interface ToastContextValue {
  notify: (message: string, tone?: ToastTone) => void
}

const ToastContext = React.createContext<ToastContextValue>({
  notify: () => {},
})

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [items, setItems] = React.useState<ToastItem[]>([])
  const nextId = React.useRef(1)

  const notify = React.useCallback((message: string, tone: ToastTone = 'info') => {
    const id = nextId.current++
    setItems((prev) => [...prev.slice(-2), { id, message, tone }])
    window.setTimeout(() => {
      setItems((prev) => prev.filter((item) => item.id !== id))
    }, 3400)
  }, [])

  return (
    <ToastContext.Provider value={{ notify }}>
      {children}
      <div
        aria-live="polite"
        className="pointer-events-none fixed right-4 bottom-20 z-50 flex max-w-sm flex-col gap-2 md:bottom-6"
      >
        {items.map((item) => (
          <div
            key={item.id}
            className={cn(
              'pointer-events-auto flex items-center gap-2.5 rounded-xl border px-4 py-2.5 text-sm shadow-lg backdrop-blur-md',
              item.tone === 'error'
                ? 'border-[var(--error)]/35 bg-[var(--panel)] text-[var(--error)]'
                : item.tone === 'success'
                  ? 'border-[var(--ok)]/30 bg-[var(--panel)] text-[var(--fg)]'
                  : 'border-[var(--line-strong)] bg-[var(--panel)] text-[var(--fg)]',
            )}
          >
            <Icon
              name={item.tone === 'error' ? 'alert' : 'check'}
              size={15}
              className={
                item.tone === 'error'
                  ? 'text-[var(--error)]'
                  : item.tone === 'success'
                    ? 'text-[var(--ok)]'
                    : 'text-[var(--accent)]'
              }
            />
            <span>{item.message}</span>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}

export function useToast() {
  return React.useContext(ToastContext)
}
