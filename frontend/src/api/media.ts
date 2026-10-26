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
