import { Input } from './ui/Input'
import { useEffect, useRef, useState } from 'react'
import type { FormEvent, KeyboardEvent as ReactKeyboardEvent } from 'react'
import { createPortal } from 'react-dom'
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { Icon } from './Icon'
import { searchPath } from './libraryPresentation'

export function SearchDock() {
  const {pathname} = useLocation()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const searching = pathname === '/search'
  const q = searching ? (params.get('q') ?? '').slice(0, 200).trim() : ''
  const [draft, setDraft] = useState(q)
  const [open, setOpen] = useState(false)
  const headerInput = useRef<HTMLInputElement>(null)
  const mobileInput = useRef<HTMLInputElement>(null)
  const expanded = open || searching

  useEffect(() => { setDraft(q) }, [q])
  useEffect(() => { if (!searching) setOpen(false) }, [searching])
  useEffect(() => {
    if (open && !searching) mobileInput.current?.focus()
  }, [open, searching])
  useEffect(() => {
    if (!searching || q) return
    const mobile = window.matchMedia('(max-width: 760px)').matches
    ;(mobile ? mobileInput : headerInput).current?.focus()
  }, [searching, q])
  useEffect(() => {
    if (!expanded || searching) return
    function onPointer(event: PointerEvent) {
      const target = event.target
      if (!(target instanceof Node)) return
      const fab = document.querySelector('.search-fab')
      if (fab && !fab.contains(target)) setOpen(false)
    }
    document.addEventListener('pointerdown', onPointer)
    return () => document.removeEventListener('pointerdown', onPointer)
  }, [expanded, searching])
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.isComposing || event.defaultPrevented) return
      if (event.key !== '/' || event.metaKey || event.ctrlKey || event.altKey) return
      const target = event.target
      if (!(target instanceof HTMLElement)) return
      if (target.closest('input, textarea, select') || target.isContentEditable) return
      event.preventDefault()
      const mobile = window.matchMedia('(max-width: 760px)').matches
      if (mobile) {
        setOpen(true)
        queueMicrotask(() => mobileInput.current?.focus())
      } else headerInput.current?.focus()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  function submit(event: FormEvent) {
    event.preventDefault()
    navigate(searchPath(draft))
  }

  function onEscape(event: ReactKeyboardEvent<HTMLInputElement>) {
    if (event.key !== 'Escape') return
    event.currentTarget.blur()
    if (!searching) setOpen(false)
  }

  return <>
    <form className="header-search" role="search" onSubmit={submit}>
      <Icon name="search" size={16} />
      <label className="sr-only" htmlFor="header-query">作品名称</label>
      <Input id="header-query" ref={headerInput} type="search" name="q" value={draft} maxLength={200}
        placeholder="搜索作品" autoComplete="off" enterKeyHint="search"
        onChange={event => setDraft(event.target.value)} onKeyDown={onEscape} />
      <button type="submit" className="sr-only">搜索</button>
    </form>
    {createPortal(<div className={`search-fab ${expanded ? 'is-open' : ''} ${searching ? 'is-active' : ''}`}>
      <button type="button" className="search-fab-toggle" aria-label="搜索作品" aria-expanded={expanded}
        tabIndex={expanded ? -1 : 0} onClick={() => setOpen(true)}>
        <Icon name="search" size={22} />
      </button>
      <form className="search-fab-form" role="search" onSubmit={submit} aria-hidden={!expanded} inert={!expanded || undefined}>
        <Icon name="search" size={18} />
        <label className="sr-only" htmlFor="mobile-query">作品名称</label>
        <Input id="mobile-query" ref={mobileInput} type="search" name="q" value={draft} maxLength={200}
          placeholder="搜索作品" autoComplete="off" enterKeyHint="search" tabIndex={expanded ? 0 : -1}
          onChange={event => setDraft(event.target.value)} onKeyDown={onEscape} />
        <button className="search-fab-go" type="submit" tabIndex={expanded ? 0 : -1}>搜索</button>
      </form>
    </div>, document.body)}
  </>
}
