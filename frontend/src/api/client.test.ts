import { afterEach, describe, expect, it, vi } from 'vitest'

import { ApiError, requestJson, setCsrfToken } from './client'

afterEach(() => { vi.unstubAllGlobals(); setCsrfToken(null); vi.useRealTimers() })

describe('API failure semantics', () => {
  it('returns the confirmed resource and sends both replace fields', async () => {
    const resource = { source_url: null, note: '', updated_at: '2026-10-24T10:00:00Z' }
    const fetchMock = vi.fn().mockResolvedValue(Response.json(resource))
    vi.stubGlobal('fetch', fetchMock)
    await expect(requestJson('/works/example/resource', {
      method: 'PUT', body: JSON.stringify({ source_url: null, note: '' }),
    })).resolves.toEqual(resource)
    expect(fetchMock).toHaveBeenCalledWith('/api/v1/works/example/resource',
      expect.objectContaining({ method: 'PUT', credentials: 'same-origin', body: '{"source_url":null,"note":""}' }))
    const headers = fetchMock.mock.calls[0][1].headers as Headers
    expect(headers.has('X-AniTrace-Demo')).toBe(false)
  })

  it('preserves a structured API error and does not retry a write', async () => {
    const fetchMock = vi.fn().mockResolvedValue(Response.json({
      error: { code: 'VALIDATION_ERROR', message: '输入有误', request_id: 'test-request' },
    }, { status: 422 }))
    vi.stubGlobal('fetch', fetchMock)
    await expect(requestJson('/works/example/resource', { method: 'PUT' }))
      .rejects.toMatchObject({ status: 422, code: 'VALIDATION_ERROR', requestId: 'test-request' })
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('does not turn a network failure into a successful save or retry', async () => {
    const fetchMock = vi.fn().mockRejectedValue(new TypeError('fetch failed'))
    vi.stubGlobal('fetch', fetchMock)
    await expect(requestJson('/works/example/resource', { method: 'PUT' }))
      .rejects.toMatchObject({ code: 'NETWORK_ERROR', status: 0 })
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('rejects HTML masquerading as successful JSON', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('<html>login</html>')))
    await expect(requestJson('/works/example')).rejects.toBeInstanceOf(ApiError)
  })

  it('accepts logout 204 without parsing JSON and includes in-memory CSRF', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(null, {status: 204}))
    vi.stubGlobal('fetch', fetchMock)
    setCsrfToken('synthetic-csrf')
    await expect(requestJson('/auth/logout', {method: 'POST'})).resolves.toBeUndefined()
    const headers = fetchMock.mock.calls[0][1].headers as Headers
    expect(headers.get('X-CSRF-Token')).toBe('synthetic-csrf')
    expect(headers.has('Authorization')).toBe(false)
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('combines caller cancellation with an independent request deadline', async () => {
    const controller = new AbortController()
    const timeoutController = new AbortController()
    const timeout = vi.spyOn(AbortSignal, 'timeout').mockReturnValue(timeoutController.signal)
    let requestSignal: AbortSignal | undefined
    vi.stubGlobal('fetch', vi.fn((_path: string, init: RequestInit) => {
      requestSignal = init.signal ?? undefined
      return new Promise((_resolve, reject) => requestSignal!.addEventListener('abort', () => reject(new Error('aborted'))))
    }))
    const request = requestJson('/preferences', {signal: controller.signal})
    expect(timeout).toHaveBeenCalledWith(15_000)
    expect(requestSignal).not.toBe(controller.signal)
    timeoutController.abort()
    await expect(request).rejects.toMatchObject({code: 'NETWORK_ERROR'})
    expect(controller.signal.aborted).toBe(false)
    timeout.mockRestore()
  })

  it('signals session expiry on business 401 and clears CSRF without retry', async () => {
    const dispatchEvent = vi.fn()
    vi.stubGlobal('window', {dispatchEvent})
    setCsrfToken('old-session')
    const fetchMock = vi.fn().mockResolvedValue(Response.json({error: {code: 'AUTH_REQUIRED'}}, {status: 401}))
    vi.stubGlobal('fetch', fetchMock)
    await expect(requestJson('/preferences')).rejects.toMatchObject({status: 401})
    expect(dispatchEvent).toHaveBeenCalledTimes(1)
    fetchMock.mockResolvedValue(new Response(null, {status: 204}))
    await requestJson('/auth/logout', {method: 'POST'})
    expect((fetchMock.mock.calls[1][1].headers as Headers).has('X-CSRF-Token')).toBe(false)
  })

  it('also expires the UI when logout discovers an already revoked session', async () => {
    const dispatchEvent = vi.fn()
    vi.stubGlobal('window', {dispatchEvent})
    const fetchMock = vi.fn().mockResolvedValue(Response.json({error: {code: 'AUTH_REQUIRED'}}, {status: 401}))
    vi.stubGlobal('fetch', fetchMock)
    await expect(requestJson('/auth/logout', {method: 'POST'})).rejects.toMatchObject({status: 401})
    expect(dispatchEvent).toHaveBeenCalledTimes(1)
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })
})
