import {
  AlertTriangle,
  Archive,
  ArrowLeft,
  ArrowRight,
  Bookmark,
  CalendarDays,
  Check,
  ChevronDown,
  ChevronRight,
  Copy,
  Download,
  ExternalLink,
  Eye,
  EyeOff,
  Film,
  Globe,
  HardDrive,
  History,
  KeyRound,
  Link2,
  LoaderCircle,
  LogOut,
  Moon,
  Pause,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Settings,
  Shield,
  Shuffle,
  SlidersHorizontal,
  Sparkles,
  Star,
  Sun,
  Trash2,
  Tv,
  Upload,
  X,
} from 'lucide-react'

const lucideIcons = {
  alert: AlertTriangle,
  archive: Archive,
  arrow: ArrowRight,
  back: ArrowLeft,
  bookmark: Bookmark,
  calendar: CalendarDays,
  check: Check,
  chevronRight: ChevronRight,
  close: X,
  copy: Copy,
  down: ChevronDown,
  download: Download,
  edit: Pencil,
  external: ExternalLink,
  eyeOff: EyeOff,
  film: Film,
  globe: Globe,
  history: History,
  key: KeyRound,
  link: Link2,
  loading: LoaderCircle,
  logout: LogOut,
  media: Tv,
  moon: Moon,
  pause: Pause,
  plus: Plus,
  refresh: RefreshCw,
  search: Search,
  settings: Settings,
  shield: Shield,
  shuffle: Shuffle,
  sliders: SlidersHorizontal,
  sparkles: Sparkles,
  star: Star,
  storage: HardDrive,
  sun: Sun,
  trash: Trash2,
  upload: Upload,
  watching: Eye,
} as const

// Preserved user-specified navigation glyphs (from docs/reference/ui.md).
const navigationPaths = {
  nav_watching: 'M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7 M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0',
  nav_bookmark: 'M6 4h12v17l-6-4-6 4Z',
  nav_check: 'm5 12 4 4L19 6',
  nav_history: 'M3 12a9 9 0 1 0 3-6.7 M3 4v5h5 M12 7v5l4 2',
} as const

export type IconName = keyof typeof lucideIcons | keyof typeof navigationPaths

export function Icon({
  name,
  size = 18,
  className,
}: {
  name: IconName
  size?: number
  className?: string
}) {
  if (name in navigationPaths) {
    return (
      <svg
        className={className}
        width={size}
        height={size}
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.65"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
        focusable="false"
      >
        <path d={navigationPaths[name as keyof typeof navigationPaths]} />
      </svg>
    )
  }
  const Glyph = lucideIcons[name as keyof typeof lucideIcons]
  return (
    <Glyph
      className={className}
      size={size}
      strokeWidth={1.65}
      aria-hidden="true"
      focusable="false"
    />
  )
}
