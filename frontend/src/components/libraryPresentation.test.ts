import { describe, expect, it } from 'vitest'
import { mediaLabel, returnLabel, safeReturnPath, searchPath } from './libraryPresentation'

describe('library navigation and uncertain availability', () => {
  it('keeps known filters and searches when returning from a work', () => {
    expect(safeReturnPath('/library/wish?media=present&offset=24')).toBe('/library/wish?media=present&offset=24')
    expect(safeReturnPath('/search?q=冰菓')).toBe('/search?q=冰菓')
    expect(safeReturnPath('/history')).toBe('/history')
    for (const path of [undefined, 1, '//evil.example', 'https://evil.example', '/subjects/other', '/library/unknown']) {
      expect(safeReturnPath(path)).toBe('/library/watching')
    }
  })
  it('builds a submit-style search location without scanning extra filters', () => {
    expect(searchPath('  冰菓  ')).toBe(`/search?${new URLSearchParams({q: '冰菓'})}`)
    expect(searchPath('   ')).toBe('/search')
    expect(returnLabel('/search?q=冰菓')).toBe('搜索结果')
    expect(returnLabel('/history')).toBe('观看记录')
    expect(returnLabel('/library/watching')).toBe('媒体墙')
  })
  it('does not label unknown or stale observations as absent', () => {
    const base = {last_known_state: null, checked_at: null, stale: false} as const
    expect(mediaLabel({...base, state: 'unknown'})).toBe('状态未知')
    expect(mediaLabel({...base, state: 'unlinked'})).toBe('待关联')
    expect(mediaLabel({...base, state: 'absent', stale: true})).toBe('待刷新')
    expect(mediaLabel({...base, state: 'absent'})).toBe('未入库')
  })
})
