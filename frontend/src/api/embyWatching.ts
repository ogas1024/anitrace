import { ApiError, requestJson } from './client'
import type { WatchRecord } from './historyTypes'

export interface EmbyWatchStatus {configured: boolean; webhook_configured: boolean; enabled: boolean; auto_record: boolean; sync_episodes: boolean; revision: number; last_received_at: string | null; mapped_media: number}
export interface EmbyMapping {id: string; work_id: string; item_id: string; item_name: string; episode_ids: number[]; revision: number; active: boolean; confirmed_at: string}
export interface EmbyEvidence {id: string; work_id: string | null; title: string; item_id: string; state: string; source: string; reason: string; revision: number; record_ids: string[]; episode_ids: number[]; occurred_at: string | null; remote_error: string | null}
export interface EmbyImport {source: 'emby'; preview_id: string; expires_at: string; total: number; limit: number; offset: number; checked_media: number; items: {work_id: string; item_id: string; name: string; episode_ids: number[]}[]}
export interface EmbyItem {item_id: string; name: string; kind: 'movie' | 'episode'; index: number | null; index_end: number | null}
export interface EvidencePage {items: EmbyEvidence[]; total: number; offset: number; limit: number}
const object = (value: unknown): value is Record<string, unknown> => value !== null && typeof value === 'object' && !Array.isArray(value)
const invalid = () => new ApiError(200, 'INVALID_RESPONSE', 'Emby 观看响应无法读取，请刷新确认。')
function isStatus(v: unknown): v is EmbyWatchStatus {
  return object(v) && ['configured', 'webhook_configured', 'enabled', 'auto_record', 'sync_episodes'].every(k => typeof v[k] === 'boolean') && Number.isInteger(v.revision) && typeof v.mapped_media === 'number' && Number.isSafeInteger(v.mapped_media) && v.mapped_media >= 0 && (v.last_received_at === null || typeof v.last_received_at === 'string')
}
function isEvidencePage(v: unknown): v is EvidencePage {
  return object(v) && Array.isArray(v.items) && v.items.every(r => object(r) && typeof r.id === 'string' && typeof r.reason === 'string' && typeof r.revision === 'number' && Array.isArray(r.episode_ids) && typeof r.title === 'string') && typeof v.total === 'number' && typeof v.offset === 'number' && typeof v.limit === 'number'
}
export async function getEmbyWatching(signal?: AbortSignal): Promise<EmbyWatchStatus> {
  const v = await requestJson<unknown>('/emby/watching', {signal})
  if (!isStatus(v)) throw invalid()
  return v
}
export function setEmbyWatching(value: EmbyWatchStatus, patch: Partial<Pick<EmbyWatchStatus, 'enabled' | 'auto_record' | 'sync_episodes'>>) {
  return requestJson<EmbyWatchStatus>('/emby/watching', {method: 'PUT', body: JSON.stringify({enabled: value.enabled, auto_record: value.auto_record, sync_episodes: value.sync_episodes, ...patch, expected_revision: value.revision})})
}
export function getMappings(work: string, signal?: AbortSignal) {return requestJson<EmbyMapping[]>(`/works/${work}/emby-watch-mappings`, {signal})}
export function getEmbyItems(work: string, signal?: AbortSignal) {return requestJson<{items: EmbyItem[]}>(`/works/${work}/emby-watch-items`, {signal})}
export function saveMapping(work: string, item: string, episodes: number[], revision: number, active = true) {
  return requestJson<EmbyMapping>(`/works/${work}/emby-watch-mappings`, {method: 'PUT', body: JSON.stringify({item_id: item, episode_ids: episodes, expected_revision: revision, active})})
}
export async function getEvidence(work?: string, offset = 0, signal?: AbortSignal): Promise<EvidencePage> {
  const params = new URLSearchParams({limit: '24', offset: String(offset)}); if (work) params.set('work_id', work)
  const v = await requestJson<unknown>(`/emby/evidence?${params}`, {signal})
  if (!isEvidencePage(v)) throw invalid()
  return v
}
export function evidenceRecords(id: string, signal?: AbortSignal) {return requestJson<WatchRecord[]>(`/emby/evidence/${id}/records`, {signal})}
export function resolveEvidence(value: EmbyEvidence, action: 'confirm' | 'ignore' | 'link', record_ids: string[] = []) {
  return requestJson<EmbyEvidence>(`/emby/evidence/${value.id}/resolve`, {method: 'POST', body: JSON.stringify({action, expected_revision: value.revision, record_ids})})
}
export function previewEmby() {return requestJson<EmbyImport>('/history/imports', {method: 'POST', body: JSON.stringify({source: 'emby', mode: 'preview'})})}
export function readEmbyPreview(id: string, offset: number) {return requestJson<EmbyImport>(`/history/imports/${id}?limit=24&offset=${offset}`)}
export function applyEmbyPreview(id: string, key: string) {
  return requestJson<{created: number; kept: number}>('/history/imports', {method: 'POST', headers: {'Idempotency-Key': key}, body: JSON.stringify({source: 'emby', mode: 'apply', preview_id: id})})
}
