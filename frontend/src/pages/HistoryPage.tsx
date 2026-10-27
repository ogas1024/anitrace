import { Button } from '../components/ui/Button'
import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { HistoryTimeline } from '../components/HistoryTimeline'
import { HistoryCalendar } from '../components/HistoryCalendar'
import { Icon } from '../components/Icon'
import { isDemoMode } from '../api/mode'

export function HistoryPage() {
  const [params, setParams] = useSearchParams(), [calendarOpen, setCalendarOpen] = useState(false)
  useEffect(() => {document.title = '观看记录 · AniTrace'}, [])
  const unknown = params.get('time') === 'unknown', selected = params.get('date') ?? ''
  function date(value: string) {setParams(value ? {date: value} : {})}
  return <div className="library-page content-width history-page">
    <header className="history-page-heading"><div><h1>观看记录</h1></div><div className="history-page-actions"><Button variant="ghost" size="icon" className="icon-button calendar-toggle" aria-label="展开观看日历" aria-expanded={calendarOpen} onClick={() => setCalendarOpen(!calendarOpen)}><Icon name="calendar" /></Button><Link className="history-add-link" to="/library/completed"><Icon data-icon="inline-start" name="edit" size={17} />补录</Link></div></header>
    {isDemoMode ? <div className="timeline-empty"><h2>示范没有个人观看历史</h2><p>正式入口可记集、补录与查看观看历程。</p></div> : <div className="history-layout"><section className="history-main-column" aria-label="观看时间线">
      <div className="timeline-toolbar"><div className="history-view-tabs"><button aria-pressed={!unknown} onClick={() => setParams(selected ? {date: selected} : {})}>{selected || '全部足迹'}</button><button aria-pressed={unknown} onClick={() => setParams({time: 'unknown'})}>记不清日期</button></div>{selected && <Button variant="link" className="text-button" onClick={() => date('')}>清除筛选</Button>}</div>
      <HistoryTimeline filters={{time: unknown ? 'unknown' : 'known', from: selected || params.get('from') || undefined, to: selected || params.get('to') || undefined}} />
    </section><aside className={`history-calendar-column ${calendarOpen ? 'is-open' : ''}`}><HistoryCalendar selected={selected} onSelect={date} /></aside></div>}
  </div>
}
