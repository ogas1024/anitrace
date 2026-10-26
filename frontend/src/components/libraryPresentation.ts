import type { CollectionStatus, WorkCard } from '../api/types'

export const collectionLabels: Record<CollectionStatus, string> = {watching: '在看', wish: '想看', completed: '看过', on_hold: '搁置', dropped: '抛弃'}
export function mediaLabel(media: WorkCard['media']) {
  if (media.stale) return '待刷新'
  return {present: '已入库', absent: '未入库', unlinked: '待关联', unknown: '状态未知'}[media.state]
}
export function readScoresPreference() {
  try { return localStorage.getItem('anitrace-show-scores') === 'true' } catch { return false }
}
export function writeScoresPreference(value: boolean) {
  try { localStorage.setItem('anitrace-show-scores', String(value)) } catch { /* Optional preference. */ }
}
export function searchPath(q: string) {
  const query = q.trim().slice(0, 200)
  return query ? `/search?${new URLSearchParams({q: query})}` : '/search'
}

export function returnLabel(path: string) {
  if (path.startsWith('/search')) return '搜索结果'
  if (path.startsWith('/history')) return '观看记录'
  return '媒体墙'
}

export function safeReturnPath(value: unknown): string {
  return typeof value === 'string' && /^\/(library\/(watching|wish|completed|on_hold|dropped)|search|history)(\?[^#]*)?$/.test(value)
    ? value : '/library/watching'
}
