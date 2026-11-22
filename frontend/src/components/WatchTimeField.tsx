import { DisclosureSummary } from './ui/DisclosureSummary'
import { Button } from './ui/Button'
import { Select } from './ui/Select'
import { Input } from './ui/Input'
import { useId } from 'react'
import type { WatchTime } from '../api/historyTypes'
import { browserZone } from '../api/history'
import { localDate, nowTime, timeLabel, todayTime } from './historyPresentation'

export function WatchTimeField({value, onChange, disabled = false}: {value: WatchTime; onChange: (value: WatchTime) => void; disabled?: boolean}) {
  const id = useId()
  const zone = value.precision === 'unknown' ? browserZone() : value.timezone
  const date = value.precision === 'range' ? value.from_date : value.precision === 'unknown' ? localDate() : value.precision === 'exact' ? localDate(new Date(value.value)) : value.value
  function precision(next: WatchTime['precision']) {
    if (next === 'unknown') onChange({precision: next})
    else if (next === 'exact') onChange(nowTime())
    else if (next === 'range') onChange({precision: next, from_date: localDate(), to_date: localDate(), timezone: zone})
    else onChange({precision: next, value: (date + '-01-01').slice(0, {day: 10, month: 7, year: 4}[next]), timezone: zone})
  }
  const exactLocal = value.precision === 'exact' ? `${localDate(new Date(value.value))}T${String(new Date(value.value).getHours()).padStart(2, '0')}:${String(new Date(value.value).getMinutes()).padStart(2, '0')}` : ''
  return <details className="watch-time-field"><DisclosureSummary><span>观看时间</span><strong>{timeLabel(value)}</strong></DisclosureSummary><div className="watch-time-options">
    <div className="history-shortcuts"><Button type="button" variant="link" className="text-button" onClick={() => onChange(nowTime())}>现在</Button><Button type="button" variant="link" className="text-button" onClick={() => onChange(todayTime())}>今天</Button><Button type="button" variant="link" className="text-button" onClick={() => {const d = new Date(); d.setDate(d.getDate() - 1); onChange({precision: 'day', value: localDate(d), timezone: browserZone()})}}>昨晚（日期）</Button></div>
    <label htmlFor={`${id}-precision`}>时间精度</label>
    <Select disabled={disabled} id={`${id}-precision`} value={value.precision} onValueChange={next => precision(next as WatchTime['precision'])}
      options={[{value: 'exact', label: '精确时刻'}, {value: 'day', label: '某一天'}, {value: 'month', label: '某个月'}, {value: 'year', label: '某一年'}, {value: 'range', label: '大致范围'}, {value: 'unknown', label: '时间未知'}]} />
    {value.precision === 'range' ? <div className="history-date-range">
      <label>开始日期<Input required type="date" value={value.from_date} onChange={e => onChange({...value, from_date: e.target.value})} /></label>
      <label>结束日期<Input required type="date" min={value.from_date} value={value.to_date} onChange={e => onChange({...value, to_date: e.target.value})} /></label>
    </div> : value.precision !== 'unknown' && <label className="history-date-value">{value.precision === 'exact' ? `时刻（${browserZone()}）` : '观看日期'}
      <Input required type={value.precision === 'exact' ? 'datetime-local' : value.precision === 'day' ? 'date' : value.precision === 'month' ? 'month' : 'text'} pattern={value.precision === 'year' ? '[0-9]{4}' : undefined} inputMode={value.precision === 'year' ? 'numeric' : undefined} value={value.precision === 'exact' ? exactLocal : value.value} onChange={e => {
        if (value.precision === 'exact') {if (e.target.value) onChange({precision: 'exact', value: new Date(e.target.value).toISOString(), timezone: browserZone()})}
        else onChange({...value, value: e.target.value})
      }} />
    </label>}

    <details className="watch-time-zone"><DisclosureSummary>时区与说明</DisclosureSummary>    {value.precision !== 'unknown' && value.precision !== 'exact' && <label>日期所在时区<Input required value={zone} onChange={e => onChange({...value, timezone: e.target.value})} /></label>}<p className="muted">{value.precision === 'unknown' ? '不会以今天代填，也不进入最近记录或年度日期筛选。' : '补录保留所选精度；录入时间不会代替实际观看时间。'}</p></details></div>
  </details>
}
