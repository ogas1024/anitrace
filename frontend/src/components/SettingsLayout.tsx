import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Icon, type IconName } from './Icon'
import { Button } from './ui/Button'

interface Section {
  id: string
  title: string
  icon: IconName
  content: ReactNode
}

function SettingsPanel({section, active}: {section: Section; active: boolean}) {
  const [visited, setVisited] = useState(active)
  useEffect(() => { if (active) setVisited(true) }, [active])
  // Mount on first visit, then keep forms and pending operations alive between sections.
  return <div hidden={!active} role="region" aria-label={section.title} className="settings-pane">
    {(active || visited) && section.content}
  </div>
}

export function SettingsLayout({sections}: {sections: Section[]}) {
  const [params] = useSearchParams()
  const active = sections.find(section => section.id === params.get('section')) ?? sections[0]
  const [open, setOpen] = useState(false)
  const heading = useRef<HTMLHeadingElement>(null)
  const previous = useRef(active.id)
  const trigger = useRef<HTMLButtonElement>(null)

  useEffect(() => { document.title = active.title + ' · 设置 · AniTrace' }, [active.title])
  useLayoutEffect(() => {
    if (previous.current === active.id) return
    previous.current = active.id
    setOpen(false)
    heading.current?.focus({preventScroll: true})
    window.scrollTo({top: 0, behavior: 'instant'})
  }, [active.id])

  return <div className="settings-page content-width">
    <aside className="settings-index" onKeyDown={event => {
      if (event.key === 'Escape' && open) { setOpen(false); trigger.current?.focus() }
    }}>
      <h1>设置</h1>
      <div className="settings-menu-trigger"><Button variant="secondary" ref={trigger} aria-label="设置目录"
        aria-controls="settings-links" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon name="outline" size={18} />目录<Icon name="down" size={15} />
      </Button></div>
      <nav id="settings-links" aria-label="设置分区" data-open={open}>
        {sections.map(section => <Link key={section.id} to={'?section=' + section.id}
          aria-current={section.id === active.id ? 'page' : undefined}
          onClick={() => {
            if (section.id === active.id) { setOpen(false); heading.current?.focus() }
          }}>
          <Icon name={section.icon} size={18} />{section.title}
        </Link>)}
      </nav>
    </aside>
    <div className="settings-content">
      <h2 ref={heading} tabIndex={-1} id="settings-section-title">{active.title}</h2>
      {sections.map(section => <SettingsPanel key={section.id} section={section} active={active.id === section.id} />)}
    </div>
  </div>
}
