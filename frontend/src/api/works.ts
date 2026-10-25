import { requestJson } from './client'
import type { Resource, ResourceInput, ResourceInspection, WorkDetail } from './types'

export const workKey = (id: string) => ['work', id] as const

export function getWork(id: string, signal?: AbortSignal) {
  return requestJson<WorkDetail>(`/works/${encodeURIComponent(id)}`, { signal })
}

export function replaceResource(id: string, value: ResourceInput) {
  return requestJson<Resource>(`/works/${encodeURIComponent(id)}/resource`, {
    method: 'PUT', body: JSON.stringify(value),
  })
}

export function inspectResource(value: {source_url: string} | {title: string}, signal: AbortSignal) {
  return requestJson<ResourceInspection>('/resources/inspect', {
    method: 'POST', body: JSON.stringify(value), signal: AbortSignal.any([signal, AbortSignal.timeout(15_000)]),
  })
}
