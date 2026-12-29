import * as React from 'react'
import { cva, type VariantProps } from 'class-variance-authority'
import { cn } from '@/lib/utils'

const buttonVariants = cva(
  'inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-lg text-sm font-medium transition-colors active:scale-[0.98] disabled:pointer-events-none disabled:opacity-45 cursor-pointer',
  {
    variants: {
      variant: {
        primary: 'bg-[var(--primary)] text-[var(--primary-ink)] hover:brightness-95',
        secondary:
          'bg-[var(--panel)] text-[var(--fg)] border border-[var(--line)] hover:bg-[var(--surface-hover)] hover:border-[var(--line-strong)]',
        ghost: 'text-[var(--muted)] hover:bg-[var(--line)] hover:text-[var(--fg)]',
        subtle:
          'bg-[var(--surface-raised)] text-[var(--fg)] hover:bg-[var(--surface-hover)]',
        destructive:
          'bg-[var(--error-bg)] text-[var(--error)] border border-transparent hover:border-[var(--error)]/40',
      },
      size: {
        sm: 'h-8 px-3 text-xs rounded-md',
        md: 'h-10 px-4 text-sm',
        lg: 'h-11 px-5 text-sm rounded-full',
        icon: 'h-10 w-10 rounded-full p-0',
      },
    },
    defaultVariants: {
      variant: 'secondary',
      size: 'md',
    },
  },
)

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, type = 'button', ...props }, ref) => (
    <button
      ref={ref}
      type={type}
      className={cn(buttonVariants({ variant, size, className }))}
      {...props}
    />
  ),
)
Button.displayName = 'Button'
