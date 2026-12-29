import { Badge } from '@/components/ui/badge'
import { MEDIA_STATUS_LABELS, type MediaStatus } from '@/lib/domain'

export function MediaStatusBadge({
  status,
  showUnknown = false,
}: {
  status?: string | null
  showUnknown?: boolean
}) {
  if (!status) return null
  if (status === 'unknown' && !showUnknown) return null

  const normalized = status as MediaStatus
  const label = MEDIA_STATUS_LABELS[normalized] ?? status

  const variant =
    normalized === 'in_library'
      ? 'ok'
      : normalized === 'missing'
        ? 'error'
        : normalized === 'ambiguous'
          ? 'warn'
          : 'muted'

  return <Badge variant={variant}>{label}</Badge>
}
