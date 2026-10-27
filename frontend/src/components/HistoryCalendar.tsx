import { Button } from './ui/Button'
import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { getHistoryCalendar } from '../api/history'
import { localDate } from './historyPresentation'
import { Icon } from './Icon'

export function HistoryCalendar({selected, onSelect}: {selected: string; onSelect: (date: string) => void}) {
  const [month, setMonth] = useState(() => (selected || localDate()).slice(0, 7))
  useEffect(() => {if (/^\d{4}-\d{2}-\d{2}$/.test(selected)) setMonth(selected.slice(0, 7))}, [selected])
  const [year, part] = month.split('-').map(Number)
  const first = `${month}-01`, last = localDate(new Date(year, part, 0, 12))
  const query = useQuery({queryKey: ['history-calendar', month], queryFn: ({signal}) => getHistoryCalendar(first, last, signal), retry: false, refetchOnWindowFocus: false})
  const days = new Map(query.data?.days.map(day => [day.date, day]) ?? [])
  const offset = (new Date(year, part - 1, 1, 12).getDay() + 6) % 7
  function move(delta: number) {setMonth(localDate(new Date(year, part - 1 + delta, 1, 12)).slice(0, 7))}
  return <section className="history-calendar" aria-label="观看日历">
    <header><h2>{year} 年 {part} 月</h2><div><Button variant="ghost" size="icon" className="icon-button" aria-label="上个月" onClick={() => move(-1)}><Icon name="back" size={16} /></Button><Button variant="ghost" size="icon" className="icon-button" aria-label="下个月" onClick={() => move(1)}><Icon name="arrow" size={16} /></Button></div></header>
    <div className="calendar-weekdays" aria-hidden="true">{'一二三四五六日'.split('').map(day => <span key={day}>{day}</span>)}</div>
    <div className="calendar-grid">{Array.from({length: offset}, (_, i) => <span key={`pad-${i}`} />)}{Array.from({length: Number(last.slice(-2))}, (_, i) => {
      const date = `${month}-${String(i + 1).padStart(2, '0')}`, activity = days.get(date)
      return <button key={date} className={`${date === localDate() ? 'is-today' : ''} ${selected === date ? 'is-selected' : ''} ${activity ? 'has-activity' : ''}`} aria-label={`${date}${activity ? `，${activity.work_count} 部作品有记录` : ''}`} aria-pressed={selected === date} onClick={() => onSelect(selected === date ? '' : date)}><span>{i + 1}</span><i aria-hidden="true" /></button>
    })}</div>
    {query.isFetching && <p className="calendar-note" role="status">正在读取本月…</p>}
    {query.isError && <p className="calendar-note" role="alert">本月记录暂时不可读。<Button variant="link" className="text-button" onClick={() => {void query.refetch()}}>重试</Button></p>}
    <p className="calendar-note"><i />有记录的日子</p>
    {selected && <Button variant="link" className="text-button" onClick={() => onSelect('')}>回到全部日期</Button>}
  </section>
}
