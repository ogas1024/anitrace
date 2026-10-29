import { ApiError, requestJson } from './client'
import type { BindingInput, CandidatePage, WorkDetail } from './types'
import type { Operation } from './collections'

export async function getCandidates(workId: string, q: string, offset: number, signal: AbortSignal) {
  const params = new URLSearchParams({work_id: workId, q, offset: String(offset), limit: '24'})
  return candidatesResponse(await requestJson<unknown>(`/media/candidates?${params}`, {signal}))
}
export async function getSeasons(id: string, offset: number, signal: AbortSignal) {
  return candidatesResponse(await requestJson<unknown>(`/media/series/${encodeURIComponent(id)}/seasons?offset=${offset}&limit=24`, {signal}))
}
export async function replaceBindings(id: string, targets: BindingInput[]) {
  const value = await requestJson<unknown>(`/works/${encodeURIComponent(id)}/bindings`, {method: 'PUT', body: JSON.stringify({targets})})
  if (!object(value) || !Array.isArray(value.bindings) || !value.bindings.every(binding)) throw invalidResponse()
  return {bindings: value.bindings}
}
export function syncEmby() {
  return requestJson<Operation>('/sync/emby', {method: 'POST', body: '{}'})
}

export interface LinkPreview {
  preview_id: string
  items: {work_id: string; title: string; air_date: string | null; candidates: CandidatePage['items']; error_code: string | null; linked: boolean; linked_label: string | null}[]
  next_after: string | null
  remaining: number
  linked: number
}
export interface MediaLinkJob {
  id: string
  state: 'queued' | 'running' | 'succeeded' | 'failed'
  phase: 'inventory' | 'matching' | 'verifying' | 'confirming' | 'done'
  media_total: number | null
  media_scanned: number
  works_total: number
  works_checked: number
  preview: LinkPreview | null
  can_apply: boolean
  error: {code: string; message: string} | null
}
function count(value: unknown) {return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0}
function isLinkJob(value: unknown): value is MediaLinkJob {
  return object(value) && typeof value.id === 'string' && typeof value.state === 'string' &&
    ['queued', 'running', 'succeeded', 'failed'].includes(value.state) && typeof value.phase === 'string' &&
    ['inventory', 'matching', 'verifying', 'confirming', 'done'].includes(value.phase) &&
    (value.media_total === null || count(value.media_total)) && count(value.media_scanned) &&
    count(value.works_total) && count(value.works_checked) && typeof value.can_apply === 'boolean' &&
    (value.preview === null || isLinkPreview(value.preview)) &&
    (value.error === null || (object(value.error) && typeof value.error.code === 'string' && typeof value.error.message === 'string'))
}
function linkJob(value: unknown): MediaLinkJob {
  if (!isLinkJob(value)) throw invalidResponse()
  return value
}
export async function previewLinks(): Promise<MediaLinkJob> {
  return linkJob(await requestJson<unknown>('/media/auto-link', {method: 'POST', body: '{}'}))
}
export async function latestLinkJob(signal?: AbortSignal): Promise<MediaLinkJob | null> {
  const value = await requestJson<unknown>('/media/auto-link', {signal})
  if (!object(value) || !('job' in value)) throw invalidResponse()
  return value.job === null ? null : linkJob(value.job)
}
function isLinkPreview(value: unknown): value is LinkPreview {
  return object(value) && typeof value.preview_id === 'string' && Array.isArray(value.items) &&
    value.items.every(row => object(row) && typeof row.work_id === 'string' && typeof row.title === 'string' &&
      nullableString(row.air_date) && nullableString(row.error_code) && Array.isArray(row.candidates) && row.candidates.every(candidate)) &&
    value.items.every(row => object(row) && typeof row.linked === 'boolean' && nullableString(row.linked_label)) &&
    nullableString(value.next_after) && typeof value.remaining === 'number' && Number.isSafeInteger(value.remaining) && value.remaining >= 0 &&
    typeof value.linked === 'number' && Number.isSafeInteger(value.linked) && value.linked >= 0
}
export async function applyLinks(preview: string, choices: {work_id: string; item_id: string}[]) {
  const value = await requestJson<unknown>(`/media/link-previews/${encodeURIComponent(preview)}/apply`, {method: 'POST', body: JSON.stringify({choices})})
  if (!object(value) || typeof value.linked !== 'number' || !Number.isSafeInteger(value.linked) || value.linked < 0) throw invalidResponse()
  return {linked: value.linked}
}

export function mediaSummary(operation: Operation) {
  const s = operation.media_summary
  if (!s) return operation.error?.message ?? '检查结束，请查看作品的入库状态。'
  return `检查 ${s.checked_targets} 个关联目标：有媒体 ${s.present_targets}、无媒体 ${s.absent_targets}、未知 ${s.unknown_targets}。另有 ${s.unlinked_works} 部未关联，未检查入库情况。${operation.error ? ` ${operation.error.message}` : ''}`
}

function object(value: unknown): value is Record<string, unknown> {return value !== null && typeof value === 'object' && !Array.isArray(value)}
function nullableString(value: unknown) {return value === null || typeof value === 'string'}
function nullableInteger(value: unknown) {return value === null || (typeof value === 'number' && Number.isSafeInteger(value) && value >= 0)}
function invalidResponse() {return new ApiError(200, 'INVALID_RESPONSE', '媒体响应无法读取，请刷新后确认。')}
function binding(value: unknown): value is WorkDetail['bindings'][number] {
  return object(value) && typeof value.id === 'string' && typeof value.kind === 'string' && ['movie', 'season'].includes(value.kind) &&
    typeof value.emby_server_id === 'string' && nullableString(value.emby_item_id) && nullableString(value.tmdb_id) &&
    nullableInteger(value.season_number) && nullableInteger(value.episode_start) && nullableInteger(value.episode_end) &&
    typeof value.confirmed_at === 'string'
}
function candidate(value: unknown): value is CandidatePage['items'][number] {
  return object(value) && typeof value.item_id === 'string' && typeof value.kind === 'string' && ['movie', 'series', 'season'].includes(value.kind) &&
    typeof value.name === 'string' && nullableInteger(value.year) && nullableString(value.tmdb_id) &&
    nullableInteger(value.season_number) && nullableString(value.series_item_id) && typeof value.match_reason === 'string'
}
function candidatesResponse(value: unknown): CandidatePage {
  if (!object(value) || !Array.isArray(value.items) || !value.items.every(candidate) ||
    typeof value.total !== 'number' || !Number.isSafeInteger(value.total) || value.total < 0 ||
    typeof value.limit !== 'number' || !Number.isSafeInteger(value.limit) || value.limit < 1 ||
    typeof value.offset !== 'number' || !Number.isSafeInteger(value.offset) || value.offset < 0) throw invalidResponse()
  return {items: value.items, total: value.total, limit: value.limit, offset: value.offset}
}
