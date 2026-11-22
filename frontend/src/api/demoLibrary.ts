// Isolated local UI reference. Replace this adapter with real collection/search APIs in P1.
import { requestJson } from './client'
import type { CollectionStatus, WorkPageResult, WorkDetail } from './types'

export type MediaFilter = 'all' | 'present' | 'absent'
export const collectionSortOptions = [
  {value: 'default', label: '默认排序'},
  {value: 'score_desc', label: '站点评分 · 高到低'},
  {value: 'score_asc', label: '站点评分 · 低到高'},
  {value: 'updated_desc', label: '收藏更新 · 最近'},
  {value: 'updated_asc', label: '收藏更新 · 最早'},
  {value: 'name_asc', label: '名称 · 升序'},
  {value: 'name_desc', label: '名称 · 降序'},
] as const
export type CollectionSort = typeof collectionSortOptions[number]['value']
export interface LibraryFilters {status?: CollectionStatus; q: string; media: MediaFilter; offset: number; sort?: CollectionSort}
export function getDemoCatalog(filters: LibraryFilters, signal: AbortSignal) {
  const params = new URLSearchParams({q: filters.q, media: filters.media, offset: String(filters.offset), limit: '24'})
  if (filters.sort) params.set('sort', filters.sort)
  if (filters.status) params.set('status', filters.status)
  return requestJson<WorkPageResult>(`/demo/catalog?${params}`, {signal})
}
export function getDemoRecommendations(signal: AbortSignal) {
  return requestJson<WorkPageResult>('/demo/recommendations', {signal})
}

export function setDemoCollection(id: string, status: CollectionStatus, revision: number) {
  return requestJson<WorkDetail>(`/demo/works/${encodeURIComponent(id)}/collection`, {
    method: 'PUT', body: JSON.stringify({status, expected_revision: revision}),
  })
}
