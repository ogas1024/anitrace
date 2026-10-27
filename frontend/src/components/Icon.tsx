import {
  ArrowLeft, ArrowRight, Bookmark, Box, CalendarDays, Check, ChevronDown,
  Eye, Grid2X2, History, Library, Link, Minus, Moon, MoreHorizontal,
  Pause, Pencil, Plus, Search, Settings, SquareArrowOutUpRight, Star, Sun, X,
} from 'lucide-react'

// One source and one stroke throughout the app. Add names here, never page-local SVGs.
const icons = {
  more: MoreHorizontal, calendar: CalendarDays, grid: Grid2X2, library: Library,
  moon: Moon, sun: Sun, edit: Pencil, link: Link, close: X, box: Box,
  arrow: ArrowRight, down: ChevronDown, check: Check, search: Search,
  bookmark: Bookmark, watching: Eye, back: ArrowLeft, external: SquareArrowOutUpRight,
  history: History, settings: Settings, plus: Plus, minus: Minus, pause: Pause, star: Star,
} as const

export type IconName = keyof typeof icons

export function Icon({name, size = 20}: {name: IconName; size?: number}) {
  const Glyph = icons[name]
  return <Glyph size={size} strokeWidth={1.65} aria-hidden="true" focusable="false" />
}
