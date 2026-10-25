// Isolated local UI reference. Replace this adapter with real collection/search APIs in P1.
import { requestJson } from './client'
import type { CollectionStatus, WorkPageResult, WorkDetail } from './types'

export type MediaFilter = 'all' | 'present' | 'absent'
export interface LibraryFilters {status?: CollectionStatus; q: string; media: MediaFilter; offset: number}
export function getDemoCatalog(filters: LibraryFilters, signal: AbortSignal) {
  const params = new URLSearchParams({q: filters.q, media: filters.media, offset: String(filters.offset), limit: '24'})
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
