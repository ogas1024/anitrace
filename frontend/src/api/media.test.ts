import { afterEach, describe, expect, it, vi } from 'vitest'
import { applyLinks, getCandidates, getSeasons, mediaSummary, previewLinks, replaceBindings, syncEmby } from './media'
import { setCsrfToken } from './client'

afterEach(() => {vi.unstubAllGlobals(); setCsrfToken(null)})
describe('media REST boundary', () => {
  it('reads encoded candidates and seasons through the local backend', async () => {
    const fetch = vi.fn().mockImplementation(() => Promise.resolve(new Response(JSON.stringify({items: [], total: 0, offset: 24, limit: 24}))))
    vi.stubGlobal('fetch', fetch)
    const signal = new AbortController().signal
    await getCandidates('work', '合成 & 作品', 24, signal)
    expect(fetch.mock.calls[0][0]).toBe('/api/v1/media/candidates?work_id=work&q=%E5%90%88%E6%88%90+%26+%E4%BD%9C%E5%93%81&offset=24&limit=24')
    expect(fetch.mock.calls[0][1].credentials).toBe('same-origin')
    await getSeasons('a/b', 0, signal)
    expect(fetch.mock.calls[1][0]).toBe('/api/v1/media/series/a%2Fb/seasons?offset=0&limit=24')
  })
  it('replaces local relations without provider credentials and does not retry failure', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({error: {code:'UPSTREAM_UNAVAILABLE',message:'暂不可读',request_id:'r'}}), {status:503}))
    vi.stubGlobal('fetch', fetch)
    setCsrfToken('synthetic-csrf')
    const targets = [{kind:'season' as const, emby_item_id:'season', episode_start:0, episode_end:12}]
    await expect(replaceBindings('work', targets)).rejects.toThrow('暂不可读')
    expect(fetch).toHaveBeenCalledTimes(1)
    const options = fetch.mock.calls[0][1]
    expect(JSON.parse(options.body)).toEqual({targets})
    expect(options.headers.get('X-CSRF-Token')).toBe('synthetic-csrf')
    expect(options.headers.get('Authorization')).toBeNull()
  })
  it('rejects malformed candidate or binding responses', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation(() => Promise.resolve(new Response(JSON.stringify({items:[{kind:'series'}],total:1,limit:24,offset:0})))))
    await expect(getCandidates('work', 'title', 0, new AbortController().signal)).rejects.toThrow('媒体响应无法读取')
    await expect(replaceBindings('work', [])).rejects.toThrow('媒体响应无法读取')
  })
  it('only accepts a background refresh and leaves final state to a subsequent read', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({id:'op',state:'queued',kind:'emby_sync',work:null,error:null}), {status:202}))
    vi.stubGlobal('fetch', fetch)
    expect((await syncEmby()).state).toBe('queued')
    expect(fetch.mock.calls[0][0]).toBe('/api/v1/sync/emby')
    expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({})
  })
  it('runs an explicit bounded automatic batch through the backend and never retries it', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(Response.json({preview_id: 'preview', items: [], next_after: null, remaining: 0, linked: 0}))
      .mockRejectedValueOnce(new TypeError('lost response'))
    vi.stubGlobal('fetch', fetch)
    setCsrfToken('synthetic-csrf')
    expect((await previewLinks(null)).linked).toBe(0)
    expect(fetch.mock.calls[0][0]).toBe('/api/v1/media/auto-link')
    expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({after: null})
    expect(fetch.mock.calls[0][1].headers.get('X-CSRF-Token')).toBe('synthetic-csrf')
    await expect(applyLinks('preview', [{work_id: 'work', item_id: 'season'}])).rejects.toMatchObject({code: 'NETWORK_ERROR'})
    expect(fetch).toHaveBeenCalledTimes(2)
    expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({choices: [{work_id: 'work', item_id: 'season'}]})
  })
  it('rejects malformed automatic results instead of announcing a false link count', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation(() => Promise.resolve(Response.json({preview_id: 'p', items: [], next_after: null, remaining: 0, linked: '1'}))))
    await expect(previewLinks(null)).rejects.toMatchObject({code: 'INVALID_RESPONSE'})
    await expect(applyLinks('p', [])).rejects.toMatchObject({code: 'INVALID_RESPONSE'})
  })
  it('distinguishes checked targets, unknown and skipped unlinked works in the refresh feedback', () => {
    expect(mediaSummary({id: 'op', kind: 'emby_sync', state: 'failed', work: null, error: {code: 'FAILED', message: '读取失败'},
      media_summary: {checked_targets: 3, present_targets: 1, absent_targets: 0, unknown_targets: 2, unlinked_works: 8}}))
      .toBe('检查 3 个关联目标：有媒体 1、无媒体 0、未知 2。另有 8 部未关联，未检查入库情况。 读取失败')
  })
})
