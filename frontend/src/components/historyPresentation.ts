import type { EpisodeIdentity, TimelineItem, WatchRecord, WatchTime } from '../api/historyTypes'
import { browserZone } from '../api/history'

export const recordLabels: Record<WatchRecord['kind'], string> = {started: '开始观看', paused: '暂停追番', resumed: '继续本轮', abandoned: '放弃本轮', episode_completed: '看完一集', work_completed: '整部看完'}
export const nowTime = (): WatchTime => ({precision: 'exact', value: new Date().toISOString(), timezone: browserZone()})
export function localDate(date = new Date()) {return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`}
export const todayTime = (): WatchTime => ({precision: 'day', value: localDate(), timezone: browserZone()})
export function episodeLabel(ep: EpisodeIdentity) {
  const type = ['第', 'SP ', 'OP ', 'ED ', 'PV ', 'MAD ', '其他 '][ep.episode_type] ?? '章节 '
  return `${type}${ep.sort}${ep.episode_type === 0 ? ' 集' : ''}${ep.name_cn || ep.name ? ` · ${ep.name_cn || ep.name}` : ''}`
}
export function timeLabel(value: WatchTime, zone = browserZone()): string {
  if (value.precision === 'unknown') return '时间未知'
  if (value.precision === 'range') return `${value.from_date} 至 ${value.to_date} · 大致范围`
  if (value.precision === 'exact') return new Intl.DateTimeFormat('zh-CN', {timeZone: zone, dateStyle: 'medium', timeStyle: 'short'}).format(new Date(value.value))
  if (value.precision === 'year') return `${value.value} 年`
  if (value.precision === 'month') return `${value.value.slice(0, 4)} 年 ${Number(value.value.slice(5))} 月`
  return value.value
}
function dayKey(value: WatchTime, zone: string) {
  if (value.precision === 'exact') {
    const parts = new Intl.DateTimeFormat('en-CA', {timeZone: zone, year: 'numeric', month: '2-digit', day: '2-digit'}).formatToParts(new Date(value.value))
    const part = (key: string) => parts.find(p => p.type === key)?.value
    return `day:${part('year')}-${part('month')}-${part('day')}`
  }
  if (value.precision === 'day') return `day:${value.value}`
  return JSON.stringify(value)
}
export function timelineGroups(items: TimelineItem[], zone: string) {
  const groups = new Map<string, {key: string; label: string; items: TimelineItem[]}>()
  for (const item of items) {
    const date = dayKey(item.watch_time, zone)
    const key = `${date}:${item.work_id}:${item.item_type === 'record' ? item.run_id ?? 'independent' : 'baseline'}`
    const label = date.startsWith('day:') ? date.slice(4) : timeLabel(item.watch_time, zone)
    const group = groups.get(key) ?? {key, label, items: []}
    if (!group.items.some(row => row.id === item.id)) group.items.push(item)
    groups.set(key, group)
  }
  return [...groups.values()]
}
