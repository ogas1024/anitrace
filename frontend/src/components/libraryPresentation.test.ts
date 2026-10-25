import { describe, expect, it } from 'vitest'
import { mediaLabel, safeReturnPath } from './libraryPresentation'

describe('library navigation and uncertain availability', () => {
  it('keeps known filters and searches when returning from a work', () => {
    expect(safeReturnPath('/library/wish?media=present&offset=24')).toBe('/library/wish?media=present&offset=24')
    expect(safeReturnPath('/search?q=冰菓')).toBe('/search?q=冰菓')
    for (const path of [undefined, 1, '//evil.example', 'https://evil.example', '/subjects/other', '/library/unknown']) {
      expect(safeReturnPath(path)).toBe('/library/watching')
    }
  })
  it('does not label unknown or stale observations as absent', () => {
    const base = {last_known_state: null, checked_at: null, stale: false} as const
    expect(mediaLabel({...base, state: 'unknown'})).toBe('状态未知')
    expect(mediaLabel({...base, state: 'unlinked'})).toBe('待关联')
    expect(mediaLabel({...base, state: 'absent', stale: true})).toBe('待刷新')
    expect(mediaLabel({...base, state: 'absent'})).toBe('未入库')
  })
})
