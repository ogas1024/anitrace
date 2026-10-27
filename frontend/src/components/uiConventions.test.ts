import { describe, expect, it } from 'vitest'

const sources = import.meta.glob<string>('../**/*.tsx', {query: '?raw', import: 'default', eager: true})

describe('shared visual language', () => {
  it('keeps icon artwork in the library and imports behind Icon', () => {
    for (const [path, source] of Object.entries(sources)) {
      expect(source, path).not.toMatch(/<(?:svg|path|polygon)\b/)
      if (!path.endsWith('/Icon.tsx')) expect(source, path).not.toMatch(/from ['"]lucide-react/)
    }
  })

  it('routes form controls and Base UI imports through shared primitives', () => {
    for (const [path, source] of Object.entries(sources)) {
      if (path.includes('/ui/')) continue
      expect(source, path).not.toMatch(/<(?:input|textarea|select)\b/)
      expect(source, path).not.toMatch(/from ['"]@base-ui\//)
    }
  })
})
