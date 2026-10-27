import { afterEach, describe, expect, it, vi } from 'vitest'
import { clearHistoryPending, getTimeline, historyPendingFor, historyRequest, recoverHistory } from './history'
import { setCsrfToken } from './client'

const work = '11111111-1111-4111-8111-111111111111'
const operation = {id: 'op', kind: 'watch_action', state: 'uncertain', local_result: 'saved', episode_results: [], error: null, work: null}
afterEach(() => {clearHistoryPending(work); vi.unstubAllGlobals(); setCsrfToken(null)})
describe('history persistence and recovery', () => {
  it('keeps an error operation reference and recovers only by GET', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(Response.json({error: {code: 'PROVIDER_REJECTED', message: '未同步', operation_id: 'op'}}, {status: 502})).mockResolvedValueOnce(Response.json({...operation, state: 'failed'}))
    vi.stubGlobal('fetch', fetch)
    await expect(historyRequest(work, `/works/${work}/watch-actions`, 'POST', {action: 'finish'}, true)).rejects.toMatchObject({operationId: 'op'})
    expect(historyPendingFor(work)?.operationId).toBe('op')
    await recoverHistory(historyPendingFor(work)!)
    expect(fetch).toHaveBeenCalledTimes(2)
    expect(fetch.mock.calls[1][0]).toBe('/api/v1/operations/op')
    expect(fetch.mock.calls[1][1].method).toBeUndefined()
    expect(historyPendingFor(work)).toBeUndefined()
  })
  it('never resends a remote write after lost response, reload identity or 404', async () => {
    const fetch = vi.fn().mockRejectedValueOnce(new TypeError('lost')).mockResolvedValue(Response.json({error: {code: 'NOT_FOUND'}}, {status: 404}))
    vi.stubGlobal('fetch', fetch)
    await expect(historyRequest(work, '/watch-actions', 'POST', {}, true)).rejects.toThrow()
    const pending = historyPendingFor(work)!
    await expect(recoverHistory(pending)).rejects.toMatchObject({status: 404})
    expect(fetch.mock.calls.map(c => c[1].method)).toEqual(['POST', undefined])
    expect(fetch.mock.calls[1][0]).toBe(`/api/v1/operations/by-request-key/${pending.key}`)
    expect(historyPendingFor(work)?.key).toBe(pending.key)
    expect(() => historyRequest(work, '/watch-actions', 'POST', {}, true)).toThrow('上次记录尚待确认')
    expect(fetch).toHaveBeenCalledTimes(2)
  })
  it('recovers a pure local write with its original body and permanent idempotency key', async () => {
    const fetch = vi.fn().mockRejectedValueOnce(new TypeError('lost')).mockResolvedValueOnce(Response.json({local_result: 'saved'}))
    vi.stubGlobal('fetch', fetch); setCsrfToken('synthetic')
    await expect(historyRequest(work, `/works/${work}/watch-records`, 'POST', {kind: 'work_completed', sync_episode: false})).rejects.toThrow()
    await recoverHistory(historyPendingFor(work)!)
    expect(fetch.mock.calls[0][1].body).toBe(fetch.mock.calls[1][1].body)
    expect((fetch.mock.calls[0][1].headers as Headers).get('Idempotency-Key')).toBe((fetch.mock.calls[1][1].headers as Headers).get('Idempotency-Key'))
    expect((fetch.mock.calls[1][1].headers as Headers).get('X-CSRF-Token')).toBe('synthetic')
    expect(historyPendingFor(work)).toBeUndefined()
  })
  it('retains the recovery identity for 202 and invalid successful responses', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(Response.json({local_result: 'pending', operation_id: 'op'}, {status: 202})).mockResolvedValueOnce(Response.json(operation))
    vi.stubGlobal('fetch', fetch)
    await historyRequest(work, '/watch-actions', 'POST', {}, true)
    expect(historyPendingFor(work)?.operationId).toBe('op')
    await recoverHistory(historyPendingFor(work)!)
    expect(historyPendingFor(work)).toBeDefined()
    clearHistoryPending(work)
    fetch.mockResolvedValueOnce(Response.json({success: true}))
    await expect(historyRequest(work, '/watch-actions', 'POST', {}, true)).rejects.toMatchObject({code: 'INVALID_RESPONSE'})
    expect(historyPendingFor(work)).toBeDefined()
  })
  it('rejects a definite validation failure without leaving a pending lock', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(Response.json({error: {code: 'REVISION_CONFLICT', message: '记录已变化'}}, {status: 409})))
    await expect(historyRequest(work, '/watch-records/record', 'PATCH', {})).rejects.toMatchObject({code: 'REVISION_CONFLICT'})
    expect(historyPendingFor(work)).toBeUndefined()
  })
  it('queries unknown times without a date filter, using the explicit timezone', async () => {
    const fetch = vi.fn().mockResolvedValue(Response.json({items: [], total: 0}))
    vi.stubGlobal('fetch', fetch)
    await getTimeline({time: 'unknown', from: '2018-01-01', timezone: 'Asia/Singapore'}, 24)
    const url = new URL(fetch.mock.calls[0][0], 'https://test.example')
    expect(url.searchParams.get('time')).toBe('unknown')
    expect(url.searchParams.get('timezone')).toBe('Asia/Singapore')
    expect(url.searchParams.has('from_date')).toBe(false)
    expect(url.searchParams.get('offset')).toBe('24')
  })
})

it('restores a persisted remote request identity after a browser module reload', async () => {
  const values = new Map<string, string>()
  vi.stubGlobal('sessionStorage', {getItem: (key: string) => values.get(key) ?? null, setItem: (key: string, value: string) => values.set(key, value)})
  const fetch = vi.fn().mockRejectedValueOnce(new TypeError('lost')).mockResolvedValueOnce(Response.json({...operation, state: 'succeeded'}))
  vi.stubGlobal('fetch', fetch)
  await expect(historyRequest(work, '/watch-actions', 'POST', {}, true)).rejects.toThrow()
  const key = historyPendingFor(work)!.key
  vi.resetModules()
  const reloaded = await import('./history')
  expect(reloaded.historyPendingFor(work)?.key).toBe(key)
  await reloaded.recoverHistory(reloaded.historyPendingFor(work)!)
  expect(fetch.mock.calls.map(c => c[1].method)).toEqual(['POST', undefined])
  expect(reloaded.historyPendingFor(work)).toBeUndefined()
})
