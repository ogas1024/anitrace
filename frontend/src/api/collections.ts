import { requestJson, ApiError } from './client'
import type { CollectionStatus, WorkCard, WorkPageResult } from './types'
import type { LibraryFilters } from './demoLibrary'

export interface Operation {
  id: string
  kind: 'collection_write' | 'bangumi_sync' | 'emby_sync'
  state: 'queued' | 'running' | 'succeeded' | 'failed' | 'uncertain'
  work: WorkCard | null
  error: {code: string; message: string} | null
  media_summary?: {checked_targets: number; present_targets: number; absent_targets: number; unknown_targets: number; unlinked_works: number} | null
}
export interface Confirmed {work: WorkCard; operation_id: string}
export interface Pending {workId: string; requestKey: string; operationId?: string; target?: CollectionStatus}
const listeners = new Set<() => void>()
const records = new Map<string, Pending>()
try {
  const raw: unknown = JSON.parse(sessionStorage.getItem('anitrace-pending-collections') ?? '[]')
  if (Array.isArray(raw)) for (const value of raw) {
    if (value && typeof value === 'object' && typeof value.workId === 'string' && typeof value.requestKey === 'string' &&
        (value.operationId === undefined || typeof value.operationId === 'string')) records.set(value.workId, value)
  }
} catch { /* Server operations remain authoritative when browser storage is unavailable. */ }
export const subscribePending = (listener: () => void) => { listeners.add(listener); return () => { listeners.delete(listener) } }
export const pendingFor = (id: string) => records.get(id)
function persist() {
  try { sessionStorage.setItem('anitrace-pending-collections', JSON.stringify([...records.values()])) } catch { /* Optional. */ }
  for (const listener of listeners) listener()
}
export function clearPending(id: string) { records.delete(id); persist() }
function remember(value: Pending) { records.set(value.workId, value); persist() }

function record(value: unknown): value is Record<string, unknown> { return value !== null && typeof value === 'object' && !Array.isArray(value) }
function nullableString(value: unknown) { return value === null || typeof value === 'string' }
function nullableNumber(value: unknown) { return value === null || (typeof value === 'number' && Number.isFinite(value)) }
function validState(value: unknown): value is Operation['state'] { return typeof value === 'string' && ['queued', 'running', 'uncertain', 'succeeded', 'failed'].includes(value) }
function validCard(value: unknown): value is WorkCard {
  if (!record(value) || !record(value.collection) || !record(value.media)) return false
  const c = value.collection, m = value.media
  return typeof value.id === 'string' && typeof value.title === 'string' &&
    typeof value.bangumi_subject_id === 'number' && Number.isSafeInteger(value.bangumi_subject_id) && value.bangumi_subject_id > 0 &&
    nullableString(value.image_url) && nullableString(value.air_date) && nullableNumber(value.score) && nullableNumber(value.rank) &&
    typeof c.present === 'boolean' && typeof c.revision === 'number' && Number.isSafeInteger(c.revision) && c.revision >= 0 &&
    (c.present ? typeof c.status === 'string' && ['wish', 'watching', 'completed', 'on_hold', 'dropped'].includes(c.status) : c.status === null) &&
    typeof m.state === 'string' && ['unlinked', 'present', 'absent', 'unknown'].includes(m.state) &&
    (m.last_known_state === null || m.last_known_state === 'present' || m.last_known_state === 'absent') &&
    typeof m.stale === 'boolean' && nullableString(m.checked_at)
}
function readResult(value: unknown): Confirmed | Operation {
  if (record(value)) {
    if (typeof value.operation_id === 'string' && validCard(value.work)) return {operation_id: value.operation_id, work: value.work}
    if (typeof value.id === 'string' && value.kind === 'collection_write' && validState(value.state) &&
        (value.work === null || validCard(value.work))) {
      const error = value.error
      if (error === null) return {id: value.id, kind: 'collection_write', state: value.state, work: value.work, error: null}
      if (record(error) && typeof error.code === 'string' && typeof error.message === 'string') return {id: value.id, kind: 'collection_write', state: value.state, work: value.work, error: {code: error.code, message: error.message}}
    }
  }
  throw new ApiError(200, 'INVALID_RESPONSE', '响应无法读取，请刷新确认修改结果。')
}

export function getLibrary(filters: LibraryFilters, signal: AbortSignal) {
  const params = new URLSearchParams({status: filters.status ?? 'watching', q: filters.q, media: filters.media, limit: '24', offset: String(filters.offset)})
  if (filters.sort) params.set('sort', filters.sort)
  return requestJson<WorkPageResult>(`/collections?${params}`, {signal})
}
export function searchWorks(q: string, offset: number, signal: AbortSignal) {
  return requestJson<WorkPageResult>(`/search?${new URLSearchParams({q, offset: String(offset), limit: '24'})}`, {signal})
}
export function getRecommendations(signal: AbortSignal) { return requestJson<Pick<WorkPageResult, 'items' | 'total'>>('/recommendations', {signal}) }
export function syncBangumi() { return requestJson<Operation>('/sync/bangumi', {method: 'POST', body: '{}'}) }
export function getOperation(id: string, signal?: AbortSignal) { return requestJson<Operation>(`/operations/${encodeURIComponent(id)}`, {signal}) }
export async function recoverPending(value: Pending, confirm = false): Promise<Operation | null> {
  const path = value.operationId ? `/operations/${encodeURIComponent(value.operationId)}` : `/operations/by-request-key/${encodeURIComponent(value.requestKey)}`
  let body: unknown
  try {
    body = await requestJson<unknown>(path)
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null
    throw error
  }
  function readOperation(body: unknown) {
    const result = readResult(body)
    if ('operation_id' in result || result.work?.id !== value.workId || (result.state === 'succeeded' && !result.work)) {
      throw new ApiError(200, 'INVALID_RESPONSE', '无法读取这部作品的操作记录。')
    }
    return result
  }
  let result = readOperation(body)
  if (confirm && result.state === 'uncertain') {
    result = readOperation(await requestJson<unknown>(`/operations/${encodeURIComponent(result.id)}/confirm-collection`, {method: 'POST'}))
  }
  if ((result.state === 'succeeded' || result.state === 'failed') && pendingFor(value.workId)?.requestKey === value.requestKey) clearPending(value.workId)
  return result
}
export async function setCollection(work: WorkCard, status: CollectionStatus): Promise<Confirmed | Operation | null> {
  if (pendingFor(work.id)) throw new ApiError(409, 'BUSY', '请先确认上次收藏修改。')
  const pending = {workId: work.id, requestKey: crypto.randomUUID(), target: status}
  remember(pending) // Persist key before sending; reload recovery never issues PUT.
  try {
    const result = readResult(await requestJson<unknown>(`/works/${encodeURIComponent(work.id)}/collection`, {
      method: 'PUT', headers: {'Idempotency-Key': pending.requestKey}, body: JSON.stringify({status, expected_revision: work.collection.revision}),
    }))
    if ('operation_id' in result) clearPending(work.id)
    else if (result.state === 'succeeded' || result.state === 'failed') clearPending(work.id)
    else remember({...pending, operationId: result.id})
    return result
  } catch (error) {
    if (error instanceof ApiError && error.status >= 400 && error.status < 500) { clearPending(work.id); throw error }
    // Network/invalid response/5xx can occur after upstream persistence. Only read.
    try { return await recoverPending(pending) } catch { return null }
  }
}
