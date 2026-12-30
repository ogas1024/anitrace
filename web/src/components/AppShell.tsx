import * as React from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import anitraceIcon from '@/assets/anitrace-icon.png'
import { api } from '@/api/client'
import { Icon, type IconName } from '@/components/Icon'
import { useTheme } from '@/components/ThemeProvider'
import { cn } from '@/lib/utils'

const NAV_ITEMS: Array<{ to: string; label: string; icon: IconName; match: (path: string) => boolean }> = [
  {
    to: '/library/watching',
    label: '在看',
    icon: 'nav_watching',
    match: (p) => p === '/' || p === '/library/watching',
  },
  {
    to: '/library/wish',
    label: '想看',
    icon: 'nav_bookmark',
    match: (p) => p === '/library/wish',
  },
  {
    to: '/library/completed',
    label: '看过',
    icon: 'nav_check',
    match: (p) => p === '/library/completed',
  },
  {
    to: '/history',
    label: '足迹',
    icon: 'nav_history',
    match: (p) => p.startsWith('/history'),
  },
]

export function AppShell() {
  const { theme, toggleTheme } = useTheme()
  const location = useLocation()
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const [mobileSearchOpen, setMobileSearchOpen] = React.useState(false)
  const mobileInputRef = React.useRef<HTMLInputElement>(null)

  const urlQuery = searchParams.get('q') ?? ''
  const [searchDraft, setSearchDraft] = React.useState<{ base: string; value: string } | null>(null)
  const searchText = searchDraft && searchDraft.base === urlQuery ? searchDraft.value : urlQuery
  const composingRef = React.useRef(false)
  const debounceTimerRef = React.useRef<number | null>(null)

  React.useEffect(() => {
    return () => {
      if (debounceTimerRef.current !== null) {
        window.clearTimeout(debounceTimerRef.current)
      }
    }
  }, [])

  const bangumiStatus = useQuery({
    queryKey: ['bangumi-status'],
    queryFn: api.getBangumiStatus,
    staleTime: 60_000,
  })

  const isLibraryRoute = location.pathname === '/' || location.pathname.startsWith('/library/')

  const syncLibraryQuery = React.useCallback(
    (value: string) => {
      if (!isLibraryRoute) return
      const next = new URLSearchParams(searchParams)
      if (value.trim()) {
        next.set('q', value)
      } else {
        next.delete('q')
      }
      next.delete('page')
      setSearchParams(next, { replace: true })
    },
    [isLibraryRoute, searchParams, setSearchParams],
  )

  // Live filter local collection without mutating URL mid-IME composition.
  const handleSearchChange = (value: string) => {
    setSearchDraft({ base: urlQuery, value })
    if (!isLibraryRoute) return
    if (debounceTimerRef.current !== null) {
      window.clearTimeout(debounceTimerRef.current)
      debounceTimerRef.current = null
    }
    if (composingRef.current) return
    debounceTimerRef.current = window.setTimeout(() => {
      debounceTimerRef.current = null
      syncLibraryQuery(value)
    }, 200)
  }

  const handleCompositionStart = () => {
    composingRef.current = true
    if (debounceTimerRef.current !== null) {
      window.clearTimeout(debounceTimerRef.current)
      debounceTimerRef.current = null
    }
  }

  const handleCompositionEnd = (value: string) => {
    composingRef.current = false
    setSearchDraft({ base: urlQuery, value })
    syncLibraryQuery(value)
  }

  const handleClearSearch = () => {
    if (debounceTimerRef.current !== null) {
      window.clearTimeout(debounceTimerRef.current)
      debounceTimerRef.current = null
    }
    setSearchDraft({ base: urlQuery, value: '' })
    syncLibraryQuery('')
  }

  // Pressing Enter submits read-only Bangumi global search (20/page).
  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (composingRef.current) return
    const trimmed = searchText.trim()
    if (!trimmed) return
    if (debounceTimerRef.current !== null) {
      window.clearTimeout(debounceTimerRef.current)
      debounceTimerRef.current = null
    }
    setMobileSearchOpen(false)
    navigate(`/search?q=${encodeURIComponent(trimmed)}`)
  }

  return (
    <div className="min-h-dvh pb-20 md:pb-10">
      <header className="sticky top-0 z-30 border-b border-[var(--line)] bg-[var(--header)] backdrop-blur-xl">
        <div className="content-container flex h-16 items-center justify-between gap-4">
          <div className="flex items-center gap-7">
            <Link
              to="/library/watching"
              className="flex items-center gap-2.5 text-lg font-semibold tracking-tight text-[var(--fg)]"
            >
              <img src={anitraceIcon} alt="" className="h-7 w-7 rounded-lg" />
              <span>AniTrace</span>
            </Link>

            <nav aria-label="主导航" className="hidden items-center gap-1 md:flex">
              {NAV_ITEMS.map((item) => {
                const active = item.match(location.pathname)
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    className={cn(
                      'inline-flex items-center gap-1.5 rounded-full px-3.5 py-2 text-sm font-medium transition-colors',
                      active
                        ? 'bg-[var(--surface-raised)] text-[var(--fg)]'
                        : 'text-[var(--muted)] hover:text-[var(--fg)]',
                    )}
                  >
                    <Icon name={item.icon} size={16} />
                    <span>{item.label}</span>
                  </NavLink>
                )
              })}
            </nav>
          </div>

          <div className="flex items-center gap-2">
            <form
              onSubmit={handleSearchSubmit}
              role="search"
              className="hidden h-9 w-56 items-center gap-2 rounded-full border border-[var(--line)] bg-[var(--input)]/80 px-3.5 text-sm transition-all focus-within:w-72 focus-within:border-[var(--accent)]/40 focus-within:bg-[var(--panel)] md:flex"
            >
              <Icon name="search" size={15} className="shrink-0 text-[var(--muted)]" />
              <input
                type="search"
                value={searchText}
                onChange={(e) => handleSearchChange(e.target.value)}
                onCompositionStart={handleCompositionStart}
                onCompositionEnd={(e) => handleCompositionEnd(e.currentTarget.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && (composingRef.current || e.nativeEvent.isComposing)) {
                    e.preventDefault()
                  }
                }}
                placeholder={isLibraryRoute ? '筛本地 · 回车搜 Bangumi' : '搜索 Bangumi 动画…'}
                aria-label="搜索动画"
                className="w-full bg-transparent text-xs text-[var(--fg)] placeholder:text-[var(--subtle)] focus:outline-none"
              />
              {searchText ? (
                <button
                  type="button"
                  onClick={handleClearSearch}
                  aria-label="清空搜索"
                  className="text-[var(--subtle)] hover:text-[var(--fg)] cursor-pointer"
                >
                  <Icon name="close" size={14} />
                </button>
              ) : null}
            </form>

            <button
              type="button"
              onClick={toggleTheme}
              aria-label={theme === 'dark' ? '切换浅色外观' : '切换深色外观'}
              title={theme === 'dark' ? '切换浅色外观' : '切换深色外观'}
              className="grid h-10 w-10 place-items-center rounded-full text-[var(--muted)] hover:bg-[var(--line)] hover:text-[var(--fg)] cursor-pointer"
            >
              <Icon name={theme === 'dark' ? 'sun' : 'moon'} size={18} />
            </button>

            <Link
              to="/settings"
              aria-label="设置"
              title="设置"
              className={cn(
                'grid h-10 w-10 place-items-center rounded-full transition-colors',
                location.pathname.startsWith('/settings')
                  ? 'bg-[var(--surface-raised)] text-[var(--fg)]'
                  : 'text-[var(--muted)] hover:bg-[var(--line)] hover:text-[var(--fg)]',
              )}
            >
              <Icon name="settings" size={18} />
            </Link>
          </div>
        </div>
      </header>

      {bangumiStatus.data?.write_paused ? (
        <div
          role="status"
          className="border-b border-[var(--warn)]/30 bg-[var(--warn-bg)] px-4 py-2.5 text-xs text-[var(--warn)]"
        >
          <div className="content-container flex flex-wrap items-center justify-between gap-2">
            <span className="flex items-center gap-2">
              <Icon name="alert" size={15} />
              Bangumi 同步写入已暂停：{bangumiStatus.data.write_paused_reason || 'Token 可能已失效'}
            </span>
            <Link to="/settings" className="underline underline-offset-2 hover:opacity-80">
              前往设置重新连接
            </Link>
          </div>
        </div>
      ) : null}

      <main className="content-container py-6">
        <Outlet />
      </main>

      {/* Mobile floating search trigger & bar above bottom nav */}
      <div className="fixed right-4 bottom-20 z-30 md:hidden">
        {mobileSearchOpen ? (
          <form
            onSubmit={handleSearchSubmit}
            className="flex w-[calc(100vw-2rem)] items-center gap-2 rounded-full border border-[var(--line-strong)] bg-[var(--panel)] px-4 py-2 shadow-xl"
          >
            <Icon name="search" size={16} className="shrink-0 text-[var(--muted)]" />
            <input
              ref={mobileInputRef}
              type="search"
              value={searchText}
              onChange={(e) => handleSearchChange(e.target.value)}
              onCompositionStart={handleCompositionStart}
              onCompositionEnd={(e) => handleCompositionEnd(e.currentTarget.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && (composingRef.current || e.nativeEvent.isComposing)) {
                  e.preventDefault()
                }
              }}
              placeholder="筛本地或回车搜 Bangumi…"
              aria-label="搜索动画"
              className="w-full bg-transparent text-sm text-[var(--fg)] placeholder:text-[var(--subtle)] focus:outline-none"
            />
            <button
              type="submit"
              className="shrink-0 rounded-full bg-[var(--primary)] px-3 py-1 text-xs font-medium text-[var(--primary-ink)]"
            >
              搜全站
            </button>
            <button
              type="button"
              onClick={() => setMobileSearchOpen(false)}
              aria-label="关闭搜索栏"
              className="grid h-7 w-7 shrink-0 place-items-center rounded-full text-[var(--muted)]"
            >
              <Icon name="close" size={16} />
            </button>
          </form>
        ) : (
          <button
            type="button"
            onClick={() => {
              setMobileSearchOpen(true)
              window.setTimeout(() => mobileInputRef.current?.focus(), 20)
            }}
            aria-label="打开搜索"
            className="grid h-12 w-12 place-items-center rounded-full border border-[var(--line-strong)] bg-[var(--panel)] text-[var(--fg)] shadow-xl"
          >
            <Icon name="search" size={19} />
          </button>
        )}
      </div>

      {/* Mobile bottom navigation */}
      <nav
        aria-label="移动导航"
        className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-4 border-t border-[var(--line)] bg-[var(--header)] pb-[env(safe-area-inset-bottom)] backdrop-blur-xl md:hidden"
      >
        {NAV_ITEMS.map((item) => {
          const active = item.match(location.pathname)
          return (
            <NavLink
              key={item.to}
              to={item.to}
              className={cn(
                'flex flex-col items-center justify-center gap-0.5 py-2.5 text-[11px] font-medium',
                active ? 'text-[var(--fg)]' : 'text-[var(--muted)]',
              )}
            >
              <Icon name={item.icon} size={19} />
              <span>{item.label}</span>
            </NavLink>
          )
        })}
      </nav>
    </div>
  )
}
