import { Button } from './ui/Button'
import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { Link, NavLink } from 'react-router-dom'
import * as m from 'motion/react-m'
import { Icon } from './Icon'
import appIcon from '../assets/anitrace-icon.png'
import { SearchDock } from './SearchDock'
import { CollectionFeedback } from './CollectionFeedback'
import { isDemoMode } from '../api/mode'

const destinations = [
  {to: '/library/watching', label: '在看', icon: 'nav_watching'},
  {to: '/library/wish', label: '想看', icon: 'nav_bookmark'},
  {to: '/library/completed', label: '看过', icon: 'nav_check'},
  {to: '/history', label: '观看记录', icon: 'nav_history'},
] as const

export function AppShell({ children }: { children: ReactNode }) {
  const [theme, setTheme] = useState<'dark' | 'light'>(() => {
    try { return localStorage.getItem('anitrace-demo-theme') === 'light' ? 'light' : 'dark' }
    catch { return 'dark' }
  })
  useEffect(() => {
    document.documentElement.dataset.theme = theme
    try { localStorage.setItem('anitrace-demo-theme', theme) } catch { /* Optional preference. */ }
  }, [theme])

  return <>
    <a className="skip-link" href="#main">跳到内容</a>
    <header className="site-header">
      <Link className="brand" to="/" aria-label="AniTrace 首页">
        <img src={appIcon} width={24} height={24} alt="" />AniTrace
      </Link>
      <nav className="header-nav" aria-label="页面导航">
        {destinations.map(item => <NavLink key={item.to} to={item.to}>{({isActive}) => <><span>{item.label}</span>{isActive && <m.span className="desktop-nav-indicator" layoutId="desktop-nav-indicator" transition={{type: 'spring', stiffness: 450, damping: 36}} />}</>}</NavLink>)}
      </nav>
      <div className="header-tools">
        <SearchDock />
        <div className="header-actions">
          <NavLink className="icon-button" to="/settings" aria-label="设置" title="设置">
            <Icon name="settings" />
          </NavLink>
          <Button variant="ghost" size="icon" className="icon-button theme-toggle" onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
            aria-label={theme === 'dark' ? '切换浅色外观' : '切换深色外观'}
            title={theme === 'dark' ? '切换浅色外观' : '切换深色外观'}>
            <Icon name={theme === 'dark' ? 'sun' : 'moon'} />
          </Button>
        </div>
      </div>
    </header>
    <main id="main" tabIndex={-1}><CollectionFeedback>{children}</CollectionFeedback></main>
    <footer className="site-footer"><span>AniTrace</span><span>属于自己的动画记录{isDemoMode ? ' · 本地示范' : ''}</span></footer>
    <nav className="mobile-nav" aria-label="移动页面导航">{destinations.map(item => <NavLink key={item.to} to={item.to}>{({isActive}) => <><Icon name={item.icon} size={22} /><span>{item.label}</span>{isActive && <m.span className="mobile-nav-indicator" layoutId="mobile-nav-indicator" transition={{type: 'spring', stiffness: 420, damping: 34}} />}</>}</NavLink>)}</nav>
  </>
}
