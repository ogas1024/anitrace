import { afterEach, expect, it, vi } from 'vitest'
import { setCsrfToken } from './client'
import { applyEmbyPreview, getEmbyWatching, getEvidence, resolveEvidence, saveMapping } from './embyWatching'
import type { EmbyEvidence } from './embyWatching'
afterEach(() => {vi.unstubAllGlobals(); setCsrfToken(null)})
it('refuses unreadable status and evidence rather than inventing configured or empty', async () => {
  vi.stubGlobal('fetch', vi.fn().mockImplementation(() => Promise.resolve(Response.json({items: [], total: 0}))))
  await expect(getEmbyWatching()).rejects.toMatchObject({code: 'INVALID_RESPONSE'})
  await expect(getEvidence()).rejects.toMatchObject({code: 'INVALID_RESPONSE'})
})
it('saves explicit merged identities with revision and CSRF, never provider secrets', async () => {
  const fetch = vi.fn().mockResolvedValue(Response.json({id: 'mapping'})); vi.stubGlobal('fetch', fetch); setCsrfToken('synthetic')
  await saveMapping('work', 'file', [101, 103], 4)
  const options = fetch.mock.calls[0][1]
  expect(JSON.parse(options.body)).toEqual({item_id: 'file', episode_ids: [101, 103], expected_revision: 4, active: true})
  expect(options.headers.get('X-CSRF-Token')).toBe('synthetic')
  expect(options.headers.get('Authorization')).toBeNull()
})
it('does not retry a lost local import; explicit recovery keeps the original key and preview', async () => {
  const fetch = vi.fn().mockRejectedValueOnce(new TypeError('lost')).mockResolvedValueOnce(Response.json({created: 1, kept: 0}))
  vi.stubGlobal('fetch', fetch)
  await expect(applyEmbyPreview('preview', 'original-key')).rejects.toMatchObject({code: 'NETWORK_ERROR'})
  expect(fetch).toHaveBeenCalledTimes(1)
  await applyEmbyPreview('preview', 'original-key')
  expect(fetch.mock.calls[0][1].body).toBe(fetch.mock.calls[1][1].body)
  expect(fetch.mock.calls[1][1].headers.get('Idempotency-Key')).toBe('original-key')
})
it('explicit source association sends only selected existing records and evidence revision', async () => {
  const fetch = vi.fn().mockResolvedValue(Response.json({state: 'recorded'})); vi.stubGlobal('fetch', fetch)
  const row: EmbyEvidence = {id: 'evidence', work_id: 'work', title: '作品', item_id: 'file', source: 'webhook', state: 'pending',
    reason: 'possible_duplicate', revision: 3, record_ids: [], episode_ids: [101], occurred_at: null, remote_error: null}
  await resolveEvidence(row, 'link', ['manual-record'])
  expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({action: 'link', expected_revision: 3, record_ids: ['manual-record']})
})
