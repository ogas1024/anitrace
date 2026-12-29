import { cn } from '@/lib/utils'

interface SwitchProps {
  checked: boolean
  onCheckedChange: (checked: boolean) => void
  disabled?: boolean
  id?: string
  'aria-label'?: string
}

export function Switch({
  checked,
  onCheckedChange,
  disabled,
  id,
  'aria-label': ariaLabel,
}: SwitchProps) {
  return (
    <button
      id={id}
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={ariaLabel}
      disabled={disabled}
      onClick={() => onCheckedChange(!checked)}
      className={cn(
        'relative inline-flex h-6 w-11 shrink-0 items-center rounded-full border transition-colors cursor-pointer disabled:cursor-not-allowed disabled:opacity-45',
        checked
          ? 'border-transparent bg-[var(--accent)]'
          : 'border-[var(--line-strong)] bg-[var(--input)]',
      )}
    >
      <span
        className={cn(
          'inline-block h-4.5 w-4.5 rounded-full transition-transform',
          checked
            ? 'translate-x-5.5 bg-[var(--primary-ink)]'
            : 'translate-x-0.5 bg-[var(--muted)]',
        )}
      />
    </button>
  )
}
