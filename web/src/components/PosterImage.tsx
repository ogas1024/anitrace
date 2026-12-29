import * as React from 'react'
import { Icon } from '@/components/Icon'
import { cn } from '@/lib/utils'

interface PosterImageProps {
  src?: string | null
  title: string
  className?: string
}

export function PosterImage({ src, title, className }: PosterImageProps) {
  const [failedSrc, setFailedSrc] = React.useState<string | null>(null)
  const failed = !src || failedSrc === src

  if (failed) {
    return (
      <div
        className={cn(
          'flex aspect-[2/3] w-full flex-col items-center justify-center gap-2 bg-[var(--surface-raised)] p-3 text-center text-xs text-[var(--subtle)]',
          className,
        )}
      >
        <Icon name="film" size={22} className="opacity-60" />
        <span className="line-clamp-3 leading-snug">{title}</span>
      </div>
    )
  }

  return (
    <img
      src={src}
      alt={title}
      loading="lazy"
      decoding="async"
      onError={() => setFailedSrc(src ?? null)}
      className={cn('aspect-[2/3] w-full object-cover bg-[var(--surface-raised)]', className)}
    />
  )
}
