import { ApiError, requestJson } from './client'
import type { TimelineItem } from './historyTypes'

export interface ImportPreview {
  preview_id: string; expires_at: string
  counts: {create_baseline: number; keep_existing: number; covered_by_history: number}
  items: {work: TimelineItem['work']; action: 'create_baseline' | 'keep_existing' | 'covered_by_history'}[]
  total: number; limit: number; offset: number
}
export interface ImportResult {import_id: string; local_result: 'saved' | 'unchanged'; created: number; kept: number; covered: number}
export interface PendingImport {previewId: string; key: string}
const storageKey = 'anitrace-pending-baseline-import'
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
let pending: PendingImport | null = null
try {
  const raw: unknown = JSON.parse(sessionStorage.getItem(storageKey) ?? 'null')
  if (raw && typeof raw === 'object' && 'previewId' in raw && typeof raw.previewId === 'string' && uuid.test(raw.previewId) &&
      'key' in raw && typeof raw.key === 'string' && uuid.test(raw.key)) pending = {previewId: raw.previewId, key: raw.key}
} catch { /* Server receipt remains authoritative when browser storage is unavailable. */ }
export const pendingImport = () => pending
function remember(value: PendingImport | null) {
  pending = value
  try {if (value) sessionStorage.setItem(storageKey, JSON.stringify(value)); else sessionStorage.removeItem(storageKey)} catch { /* Optional reload recovery. */ }
}
const object = (value: unknown): value is Record<string, unknown> => Boolean(value) && typeof value === 'object'
const count = (value: unknown): value is number => typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 && value <= 10000
function item(value: unknown): value is ImportPreview['items'][number] {
  if (!object(value) || !object(value.work)) return false
  const work = value.work
  return typeof work.id === 'string' && uuid.test(work.id) && typeof work.bangumi_subject_id === 'number' &&
    Number.isSafeInteger(work.bangumi_subject_id) && work.bangumi_subject_id > 0 && typeof work.name === 'string' &&
    typeof work.name_cn === 'string' && (work.image_url === null || typeof work.image_url === 'string') &&
    ['create_baseline', 'keep_existing', 'covered_by_history'].includes(String(value.action))
}
function readPreview(value: unknown): ImportPreview {
  if (!object(value) || typeof value.preview_id !== 'string' || !uuid.test(value.preview_id) ||
      typeof value.expires_at !== 'string' || !Number.isFinite(Date.parse(value.expires_at)) ||
      !object(value.counts) || !count(value.counts.create_baseline) || !count(value.counts.keep_existing) || !count(value.counts.covered_by_history) ||
      !count(value.total) || value.total !== value.counts.create_baseline + value.counts.keep_existing + value.counts.covered_by_history ||
      !count(value.limit) || value.limit < 1 || value.limit > 100 || typeof value.offset !== 'number' || !Number.isSafeInteger(value.offset) || value.offset < 0 ||
      !Array.isArray(value.items) || !value.items.every(item) || value.items.length !== Math.max(0, Math.min(value.limit, value.total - value.offset))) {
    throw new ApiError(200, 'INVALID_RESPONSE', '预览内容无法读取，请重新预览。')
  }
  return {preview_id: value.preview_id, expires_at: value.expires_at,
    counts: {create_baseline: value.counts.create_baseline, keep_existing: value.counts.keep_existing, covered_by_history: value.counts.covered_by_history},
    items: value.items, total: value.total, limit: value.limit, offset: value.offset}
}
export function previewImport() {
  return requestJson<unknown>('/history/imports', {method: 'POST', body: JSON.stringify({source: 'bangumi_baseline', mode: 'preview'})}).then(readPreview)
}
export function importPage(id: string, offset: number) {
  return requestJson<unknown>(`/history/imports/${encodeURIComponent(id)}?limit=24&offset=${offset}`).then(value => {
    const result = readPreview(value)
    if (result.preview_id !== id || result.offset !== offset) throw new ApiError(200, 'INVALID_RESPONSE', '预览分页已改变，请重新预览。')
    return result
  })
}
async function send(value: PendingImport): Promise<ImportResult> {
  try {
    const result = await requestJson<ImportResult>('/history/imports', {method: 'POST',
      headers: {'Idempotency-Key': value.key}, body: JSON.stringify({source: 'bangumi_baseline', mode: 'apply', preview_id: value.previewId})})
    if (!result || result.import_id !== value.previewId || !['saved', 'unchanged'].includes(result.local_result) ||
        ![result.created, result.kept, result.covered].every(count => Number.isSafeInteger(count) && count >= 0 && count <= 10000)) {
      throw new ApiError(200, 'INVALID_RESPONSE', '导入结果无法读取，请确认上次导入结果。')
    }
    remember(null)
    return result
  } catch (reason) {
    if (reason instanceof ApiError && ['PREVIEW_EXPIRED', 'PREVIEW_STALE', 'SYNC_REQUIRED', 'NOT_FOUND', 'IDEMPOTENCY_CONFLICT', 'VALIDATION_ERROR'].includes(reason.code)) remember(null)
    throw reason
  }
}
export function applyImport(previewId: string) {
  if (pending) throw new ApiError(409, 'IMPORT_PENDING', '请先确认上次导入结果。')
  const value = {previewId, key: crypto.randomUUID()}
  remember(value)
  return send(value)
}
export function recoverImport() {
  if (!pending) throw new ApiError(409, 'NO_PENDING_IMPORT', '没有待确认的导入。')
  return send(pending)
}
