import * as React from 'react'
import { cva, type VariantProps } from 'class-variance-authority'
import { cn } from '@/lib/utils'

const badgeVariants = cva(
  'inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium leading-5',
  {
    variants: {
      variant: {
        default: 'bg-[var(--surface-raised)] text-[var(--fg)] border border-[var(--line)]',
        muted: 'bg-[var(--panel)] text-[var(--muted)] border border-[var(--line)]',
        ok: 'bg-[var(--ok-bg)] text-[var(--ok)]',
        warn: 'bg-[var(--warn-bg)] text-[var(--warn)]',
        error: 'bg-[var(--error-bg)] text-[var(--error)]',
        accent: 'bg-[var(--accent)]/15 text-[var(--accent)]',
      },
    },
    defaultVariants: {
      variant: 'default',
    },
  },
)

export interface BadgeProps
  extends React.HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

export function Badge({ className, variant, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ variant, className }))} {...props} />
}
