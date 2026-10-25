import { describe, expect, it } from 'vitest'
import { changeSource, emptyTags, canInspectUrl, normalizedInput } from './resourceDraft'

describe('current release drafts', () => {
  it('changing a source drops the previous title and tags but retains the note', () => {
    const draft = {source_url:'https://dmhy.org/topics/view/123.html', source_title:'old', note:'keep', tags:{...emptyTags(), resolution:'1080p' as const}}
    expect(changeSource(draft, 'https://example.com/new')).toEqual({source_url:'https://example.com/new', source_title:null, note:'keep', tags:emptyTags()})
    expect(draft.tags.resolution).toBe('1080p')
  })
  it('normalizes only group input and preserves manual corrections', () => {
    const draft = {source_url:null, source_title:'[1080p]', note:'', tags:{...emptyTags(), resolution:'720p' as const, release_groups:[' A', '', 'A']}}
    expect(normalizedInput(draft).tags).toEqual({...emptyTags(), resolution:'720p', release_groups:['A']})
  })
  it('lets the backend decide site support without a frontend domain list', () => {
    for (const url of ['https://dmhy.org/topics/view/123_Example.html', 'https://mikanani.me/Home/Episode/example', 'https://nyaa.si/view/123', 'https://new.example/resource/1']) expect(canInspectUrl(url)).toBe(true)
    for (const url of ['javascript:alert(1)', 'https://user@dmhy.org/topics/view/123.html', 'not a url', 'https://example.org/with space']) expect(canInspectUrl(url)).toBe(false)
  })
})
