import {
  ArrowLeft, ArrowRight, Bookmark, Box, CalendarDays, Check, ChevronDown,
  List, UserRound, MonitorPlay, RefreshCw, Archive, Eye, Grid2X2, History, Library, Link, Minus, Moon, MoreHorizontal,
  Pause, Pencil, Plus, Search, Settings, SquareArrowOutUpRight, Star, Sun, X, LoaderCircle,
} from 'lucide-react'

// Shared library glyphs and approved navigation artwork live only in this adapter.
const icons = {
  outline: List, account: UserRound, media: MonitorPlay, refresh: RefreshCw, archive: Archive,
  more: MoreHorizontal, loading: LoaderCircle, calendar: CalendarDays, grid: Grid2X2, library: Library,
  moon: Moon, sun: Sun, edit: Pencil, link: Link, close: X, box: Box,
  arrow: ArrowRight, down: ChevronDown, check: Check, search: Search,
  bookmark: Bookmark, watching: Eye, back: ArrowLeft, external: SquareArrowOutUpRight,
  history: History, settings: Settings, plus: Plus, minus: Minus, pause: Pause, star: Star,
} as const

// The four original navigation glyphs explicitly preferred by the user.
const navigationPaths = {
  nav_watching: 'M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7 M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0',
  nav_bookmark: 'M6 4h12v17l-6-4-6 4Z',
  nav_check: 'm5 12 4 4L19 6',
  nav_history: 'M3 12a9 9 0 1 0 3-6.7 M3 4v5h5 M12 7v5l4 2',
} as const

export type IconName = keyof typeof icons | keyof typeof navigationPaths

export function Icon({name, size = 20, className, 'data-icon': dataIcon}: {name: IconName; size?: number; className?: string; 'data-icon'?: string}) {
  if (name in navigationPaths) return <svg className={className} data-icon={dataIcon} width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false"><path d={navigationPaths[name as keyof typeof navigationPaths]} /></svg>
  const Glyph = icons[name as keyof typeof icons]
  return <Glyph className={className} data-icon={dataIcon} size={size} strokeWidth={1.65} aria-hidden="true" focusable="false" />
}
