import { afterEach, expect, it, vi } from 'vitest'

const id = '11111111-1111-4111-8111-111111111111'
const result = {import_id: id, local_result: 'saved', created: 3, kept: 1, covered: 2}
afterEach(() => {vi.unstubAllGlobals(); vi.resetModules()})

it('explicitly recovers a lost local import with the original identity after reload', async () => {
  const values = new Map<string, string>()
  vi.stubGlobal('sessionStorage', {getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => values.set(key, value), removeItem: (key: string) => values.delete(key)})
  const fetch = vi.fn().mockRejectedValueOnce(new TypeError('lost')).mockResolvedValueOnce(Response.json(result))
  vi.stubGlobal('fetch', fetch)
  const api = await import('./historyImports')
  await expect(api.applyImport(id)).rejects.toMatchObject({code: 'NETWORK_ERROR'})
  expect(fetch).toHaveBeenCalledTimes(1)
  const original = api.pendingImport()
  expect(original?.previewId).toBe(id)
  expect(() => api.applyImport(id)).toThrow('请先确认')
  vi.resetModules()
  const restored = await import('./historyImports')
  expect(restored.pendingImport()).toEqual(original)
  expect(fetch).toHaveBeenCalledTimes(1)
  await expect(restored.recoverImport()).resolves.toEqual(result)
  expect(fetch.mock.calls[0][1].body).toBe(fetch.mock.calls[1][1].body)
  expect((fetch.mock.calls[0][1].headers as Headers).get('Idempotency-Key')).toBe((fetch.mock.calls[1][1].headers as Headers).get('Idempotency-Key'))
  expect(restored.pendingImport()).toBeNull()
})

it('rejects stale previews and keeps the pending identity for unavailable storage or unreadable receipts', async () => {
  const fetch = vi.fn().mockResolvedValueOnce(Response.json({error: {code: 'PREVIEW_STALE', message: '请重新预览'}}, {status: 409}))
    .mockResolvedValueOnce(Response.json({error: {code: 'STORAGE_UNAVAILABLE'}}, {status: 503}))
    .mockResolvedValueOnce(Response.json({...result, created: -1}))
    .mockResolvedValueOnce(Response.json(result))
  vi.stubGlobal('fetch', fetch)
  const api = await import('./historyImports')
  await expect(api.applyImport(id)).rejects.toMatchObject({code: 'PREVIEW_STALE'})
  expect(api.pendingImport()).toBeNull()
  await expect(api.applyImport(id)).rejects.toMatchObject({status: 503})
  const key = api.pendingImport()?.key
  await expect(api.recoverImport()).rejects.toMatchObject({code: 'INVALID_RESPONSE'})
  expect(api.pendingImport()?.key).toBe(key)
  await api.recoverImport()
  expect(api.pendingImport()).toBeNull()
})

it('previews and paginates locally without applying candidates, forwarding CSRF only to POST', async () => {
  const fetch = vi.fn().mockImplementation(async () => Response.json({preview_id: id, expires_at: '2099-01-01T00:00:00Z', counts: {create_baseline: 0, keep_existing: 0, covered_by_history: 0}, items: [], total: 0, limit: 24, offset: 0}))
  vi.stubGlobal('fetch', fetch)
  const api = await import('./historyImports')
  const client = await import('./client')
  client.setCsrfToken('synthetic')
  await api.previewImport()
  fetch.mockImplementationOnce(async () => Response.json({preview_id: id, expires_at: '2099-01-01T00:00:00Z', counts: {create_baseline: 0, keep_existing: 0, covered_by_history: 0}, items: [], total: 0, limit: 24, offset: 24}))
  await api.importPage(id, 24)
  expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({source: 'bangumi_baseline', mode: 'preview'})
  expect((fetch.mock.calls[0][1].headers as Headers).get('X-CSRF-Token')).toBe('synthetic')
  expect(fetch.mock.calls[1][0]).toBe(`/api/v1/history/imports/${id}?limit=24&offset=24`)
  expect(fetch.mock.calls[1][1].method).toBeUndefined()
  expect(api.pendingImport()).toBeNull()
})

it('rejects malformed preview counts instead of showing a partial candidate set', async () => {
  vi.stubGlobal('fetch', vi.fn().mockImplementation(async () => Response.json({preview_id: id, expires_at: '2099-01-01T00:00:00Z', counts: {create_baseline: 30, keep_existing: 0, covered_by_history: 0}, items: [], total: 30, limit: 24, offset: 0})))
  const api = await import('./historyImports')
  await expect(api.previewImport()).rejects.toMatchObject({code: 'INVALID_RESPONSE'})
  expect(api.pendingImport()).toBeNull()
})
