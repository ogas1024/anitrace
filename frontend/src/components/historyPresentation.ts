import type { EpisodeIdentity, TimelineItem, WatchRecord, WatchTime } from '../api/historyTypes'
import { browserZone } from '../api/history'

export const recordLabels: Record<WatchRecord['kind'], string> = {started: '开始观看', paused: '暂停追番', resumed: '继续本轮', abandoned: '放弃本轮', episode_completed: '看完一集', work_completed: '整部看完'}
export const nowTime = (): WatchTime => ({precision: 'exact', value: new Date().toISOString(), timezone: browserZone()})
export function localDate(date = new Date()) {return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`}
export const todayTime = (): WatchTime => ({precision: 'day', value: localDate(), timezone: browserZone()})
export function runLabel(number: number, priorUncounted = false) {
  const ordinal = number + (priorUncounted ? 1 : 0)
  const names = ['首刷', '二刷', '三刷', '四刷', '五刷', '六刷', '七刷', '八刷', '九刷', '十刷']
  const label = names[ordinal - 1] ?? `${ordinal} 刷`
  return `${priorUncounted ? '至少' : ''}${label}`
}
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

export function episodeRange(episodes: EpisodeIdentity[]): string {
  const unique = [...new Map(episodes.map(ep => [ep.episode_id, ep])).values()]
  const regular = unique.filter(ep => ep.episode_type === 0 && Number.isInteger(ep.sort)).sort((a, b) => a.sort - b.sort)
  const ranges: string[] = []
  for (let i = 0; i < regular.length; i++) {
    const start = regular[i].sort
    let end = start
    while (i + 1 < regular.length && regular[i + 1].sort === end + 1) end = regular[++i].sort
    ranges.push(start === end ? String(start) : `${start}–${end}`)
  }
  const other = unique.filter(ep => ep.episode_type !== 0 || !Number.isInteger(ep.sort))
  return [...(ranges.length ? [`第 ${ranges.join('、')} 集`] : []), ...other.map(ep => episodeLabel(ep).split(' · ')[0])].join('、')
}
export function eventSummary(items: TimelineItem[]): string {
  const episodes = items.flatMap(item => item.item_type === 'record' && item.kind === 'episode_completed' && item.episode ? [item.episode] : [])
  const kinds = new Set(items.filter(item => item.item_type === 'record').map(item => item.kind))
  const parts: string[] = []
  if (items.some(item => item.item_type === 'baseline')) parts.push('过去看过')
  if (kinds.has('started')) parts.push('开始观看')
  if (episodes.length) parts.push(`${kinds.has('started') ? '' : '观看'}${episodeRange(episodes)}`)
  else if (kinds.has('episode_completed')) parts.push('看完一集')
  if (kinds.has('work_completed')) parts.push('整部看完')
  if (kinds.has('abandoned')) parts.push('结束这次观看')
  if (!parts.length) {
    if (kinds.has('paused')) parts.push('暂时搁置')
    if (kinds.has('resumed')) parts.push('继续观看')
  }
  const repeated = episodes.length - new Set(episodes.map(ep => ep.episode_id)).size
  if (repeated) parts.push(`含 ${repeated} 次单集重看`)
  return parts.join(' · ')
}
