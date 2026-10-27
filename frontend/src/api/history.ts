import { ApiError, requestJson } from './client'
import type { Episodes, HistoryCalendar, HistoryOperation, HistoryResult, Timeline, Watching, Viewings } from './historyTypes'

export const browserZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
export const watchingKey = (id: string) => ['watching', id]
export interface TimelineFilters {workId?: string; runId?: string; standalone?: boolean; episodesOnly?: boolean; time?: 'known' | 'unknown'; from?: string; to?: string; timezone?: string}
export function getTimeline(filters: TimelineFilters, offset: number, signal?: AbortSignal) {
  const params = new URLSearchParams({time: filters.time ?? 'known', timezone: filters.timezone ?? browserZone(), limit: '24', offset: String(offset)})
  if (filters.standalone) params.set('standalone', 'true')
  if (filters.episodesOnly) params.set('episodes_only', 'true')
  if (filters.workId) params.set('work_id', filters.workId)
  if (filters.runId) params.set('run_id', filters.runId)
  if (filters.time !== 'unknown') {
    if (filters.from) params.set('from_date', filters.from)
    if (filters.to) params.set('to_date', filters.to)
  }
  return requestJson<Timeline>(`/timeline?${params}`, {signal})
}
export function getWatching(id: string, offset = 0, signal?: AbortSignal) { return requestJson<Watching>(`/works/${encodeURIComponent(id)}/watching?limit=24&offset=${offset}`, {signal}) }
export function getViewings(id: string, offset = 0, signal?: AbortSignal) { return requestJson<Viewings>(`/works/${encodeURIComponent(id)}/viewings?limit=24&offset=${offset}`, {signal}) }
export function getEpisodes(id: string, runId: string | null, offset: number, signal?: AbortSignal) {
  const params = new URLSearchParams({limit: '100', offset: String(offset)})
  if (runId) params.set('run_id', runId)
  return requestJson<Episodes>(`/works/${encodeURIComponent(id)}/episodes?${params}`, {signal})
}

// One durable browser identity per work; unresolved remote writes are recovered by GET only.
export interface HistoryPending {workId: string; key: string; path: string; method: string; body: string; remote: boolean; operationId?: string}
const records = new Map<string, HistoryPending>()
const resolutions = new Map<string, {key: string; result: HistoryResult | HistoryOperation}>()
export const historyResolutionFor = (id: string) => resolutions.get(id)
const listeners = new Set<() => void>()
try {
  const raw: unknown = JSON.parse(sessionStorage.getItem('anitrace-pending-history') ?? '[]')
  if (Array.isArray(raw)) for (const value of raw) {
    if (value && typeof value === 'object' && typeof value.workId === 'string' && typeof value.key === 'string' &&
      typeof value.path === 'string' && value.path.startsWith('/') && typeof value.method === 'string' &&
      typeof value.body === 'string' && typeof value.remote === 'boolean' &&
      (value.operationId === undefined || typeof value.operationId === 'string')) records.set(value.workId, value)
  }
} catch { /* Server idempotency remains authoritative if storage is unavailable. */ }
export const historyPendingFor = (id: string) => records.get(id)
export const subscribeHistoryPending = (listener: () => void) => {listeners.add(listener); return () => {listeners.delete(listener)}}
function persist() {
  try {sessionStorage.setItem('anitrace-pending-history', JSON.stringify([...records.values()]))} catch { /* Optional reload recovery. */ }
  listeners.forEach(listener => listener())
}
export function clearHistoryPending(id: string) {records.delete(id); persist()}
function remember(value: HistoryPending) {records.set(value.workId, value); resolutions.delete(value.workId); persist()}
export function historyRequest(workId: string, path: string, method: string, body: object, remote = false) {
  if (records.has(workId)) throw new ApiError(409, 'HISTORY_PENDING', '上次记录尚待确认，请先确认保存结果。')
  const pending = {workId, key: crypto.randomUUID(), path, method, body: JSON.stringify(body), remote}
  remember(pending)
  return send(pending)
}
function readResult(value: unknown): HistoryResult {
  if (!value || typeof value !== 'object' || !('local_result' in value) || !['saved', 'unchanged', 'pending'].includes(String(value.local_result))) {
    throw new ApiError(200, 'INVALID_RESPONSE', '保存响应无法读取，请先确认结果。')
  }
  for (const key of ['operation_id', 'remote_operation_id', 'remote_error'] as const) {
    const field: unknown = Reflect.get(value, key)
    if (field !== undefined && field !== null && typeof field !== 'string') throw new ApiError(200, 'INVALID_RESPONSE', '保存响应无法读取，请先确认结果。')
  }
  return value as HistoryResult
}
async function send(pending: HistoryPending): Promise<HistoryResult> {
  try {
    const result = readResult(await requestJson<unknown>(pending.path, {method: pending.method, body: pending.body, headers: {'Idempotency-Key': pending.key}}))
    const operationId = result.operation_id ?? result.remote_operation_id
    if (pending.remote && !operationId) throw new ApiError(200, 'INVALID_RESPONSE', '远端保存缺少确认编号，请先只读确认。')
    if (operationId) remember({...pending, remote: true, operationId})
    else {resolutions.set(pending.workId, {key: pending.key, result}); clearHistoryPending(pending.workId)}
    return result
  } catch (error) {
    if (error instanceof ApiError && error.operationId) remember({...pending, remote: true, operationId: error.operationId})
    else if (error instanceof ApiError && error.status >= 400 && error.status < 500) clearHistoryPending(pending.workId)
    throw error
  }
}
export async function recoverHistory(pending: HistoryPending): Promise<HistoryResult | HistoryOperation> {
  // Pure local writes may explicitly recover the original result with the same permanent key.
  if (!pending.remote) return send(pending)
  const path = pending.operationId ? `/operations/${encodeURIComponent(pending.operationId)}` : `/operations/by-request-key/${encodeURIComponent(pending.key)}`
  const value = await requestJson<HistoryOperation>(path)
  if (!value || !['queued', 'running', 'succeeded', 'failed', 'uncertain'].includes(value.state) ||
      !['saved', 'unchanged', 'pending', null].includes(value.local_result) || !Array.isArray(value.episode_results) || value.episode_results.some(ep => !ep || !Number.isSafeInteger(ep.episode_id) || ep.episode_id <= 0 || !['confirmed', 'unchanged', 'failed', 'uncertain'].includes(ep.state))) {
    throw new ApiError(200, 'INVALID_RESPONSE', '无法确认保存结果，请稍后刷新。')
  }
  if (value.state === 'succeeded' || value.state === 'failed') {resolutions.set(pending.workId, {key: pending.key, result: value}); clearHistoryPending(pending.workId)}
  return value
}

export function getHistoryCalendar(from: string, to: string, signal?: AbortSignal) {return requestJson<HistoryCalendar>(`/timeline/calendar?${new URLSearchParams({from_date: from, to_date: to, timezone: browserZone()})}`, {signal})}
