import { afterEach, describe, expect, it, vi } from 'vitest'

import { ApiError, requestJson } from './client'

afterEach(() => { vi.unstubAllGlobals() })

describe('API failure semantics', () => {
  it('returns the confirmed resource and sends both replace fields', async () => {
    const resource = { source_url: null, note: '', updated_at: '2026-10-24T10:00:00Z' }
    const fetchMock = vi.fn().mockResolvedValue(Response.json(resource))
    vi.stubGlobal('fetch', fetchMock)
    await expect(requestJson('/works/example/resource', {
      method: 'PUT', body: JSON.stringify({ source_url: null, note: '' }),
    })).resolves.toEqual(resource)
    expect(fetchMock).toHaveBeenCalledWith('/api/v1/works/example/resource',
      expect.objectContaining({ method: 'PUT', credentials: 'omit', body: '{"source_url":null,"note":""}' }))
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
})
