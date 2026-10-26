import { afterEach, describe, expect, it, vi } from 'vitest'
import { getCandidates, getSeasons, replaceBindings, syncEmby } from './media'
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
})
