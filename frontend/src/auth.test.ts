import { describe, expect, it } from 'vitest'
import { safeNext } from './auth'

describe('login next path', () => {
  it('accepts app pages including search and reserved history', () => {
    expect(safeNext('/history')).toBe('/history')
    expect(safeNext('/search?q=冰菓')).toBe('/search?q=冰菓')
    expect(safeNext('/library/wish?media=present')).toBe('/library/wish?media=present')
    expect(safeNext('/settings')).toBe('/settings')
  })
  it('rejects external or login-loop targets', () => {
    expect(safeNext(null)).toBe('/library/watching')
    expect(safeNext('/login')).toBe('/library/watching')
    expect(safeNext('//evil.example')).toBe('/library/watching')
    expect(safeNext('/history/../settings')).toBe('/library/watching')
    expect(safeNext('/search\n/settings')).toBe('/library/watching')
  })
})
