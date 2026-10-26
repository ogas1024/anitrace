import { afterEach, describe, expect, it, vi } from 'vitest'
import { clearPending, pendingFor, recoverPending, setCollection } from './collections'
import type { WorkCard } from './types'
const work: WorkCard = {id: '11111111-1111-4111-8111-111111111111', bangumi_subject_id: 101, title: 'fixture', image_url: null, air_date: null, score: null, rank: null,
  collection: {present: true, status: 'wish', revision: 1}, media: {state: 'unlinked', last_known_state: null, checked_at: null, stale: false}}
const operation = {id: '22222222-2222-4222-8222-222222222222', kind: 'collection_write', state: 'uncertain', work, error: null}
afterEach(() => { clearPending(work.id); vi.unstubAllGlobals() })
describe('reliable collection requests', () => {
  it('sends one PUT with a stable request key, clearing only on confirmation', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({work, operation_id: operation.id})))
    vi.stubGlobal('fetch', fetch)
    const response = await setCollection(work, 'watching')
    expect(response).toEqual({work, operation_id: operation.id})
    expect(fetch).toHaveBeenCalledTimes(1)
    const init = fetch.mock.calls[0][1]
    expect(init.headers.get('Idempotency-Key')).toMatch(/^[0-9a-f-]{36}$/)
    expect(JSON.parse(init.body)).toEqual({status: 'watching', expected_revision: 1})
    expect(pendingFor(work.id)).toBeUndefined()
  })
  it('keeps 202 pending, recovering with GET and never replays PUT', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(new Response(JSON.stringify(operation), {status: 202})).mockResolvedValueOnce(new Response(JSON.stringify({...operation, state: 'succeeded'})))
    vi.stubGlobal('fetch', fetch)
    expect(await setCollection(work, 'watching')).toEqual(operation)
    const pending = pendingFor(work.id)!
    expect(pending.operationId).toBe(operation.id)
    expect((await recoverPending(pending))?.state).toBe('succeeded')
    expect(fetch.mock.calls.map(call => call[1].method ?? 'GET')).toEqual(['PUT', 'GET'])
    expect(pendingFor(work.id)).toBeUndefined()
  })
  it('lost response and unknown key preserve the request for explicit user recovery', async () => {
    const fetch = vi.fn().mockRejectedValueOnce(new TypeError('offline')).mockResolvedValueOnce(new Response('{}', {status: 404}))
    vi.stubGlobal('fetch', fetch)
    expect(await setCollection(work, 'watching')).toBeNull()
    expect(pendingFor(work.id)?.requestKey).toBeTruthy()
    expect(fetch).toHaveBeenCalledTimes(2)
    expect(fetch.mock.calls[1][0]).toContain('/operations/by-request-key/')
    expect(fetch.mock.calls[1][1].method).toBeUndefined()
  })
  it('definite conflict clears pending and never retries', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({error: {code: 'STATE_CHANGED', message: '状态已变化'}}), {status: 409}))
    vi.stubGlobal('fetch', fetch)
    await expect(setCollection(work, 'watching')).rejects.toMatchObject({code: 'STATE_CHANGED'})
    expect(fetch).toHaveBeenCalledTimes(1)
    expect(pendingFor(work.id)).toBeUndefined()
  })
  it('invalid success body triggers read-only recovery, never success', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(new Response(JSON.stringify({work: {id: work.id}, operation_id: operation.id}))).mockResolvedValueOnce(new Response('{}', {status: 404}))
    vi.stubGlobal('fetch', fetch)
    expect(await setCollection(work, 'watching')).toBeNull()
    expect(pendingFor(work.id)).toBeDefined()
    expect(fetch.mock.calls.map(call => call[1].method ?? 'GET')).toEqual(['PUT', 'GET'])
  })
})
