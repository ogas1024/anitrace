import { describe, expect, it } from 'vitest'

const sources = import.meta.glob<string>('../**/*.tsx', {query: '?raw', import: 'default', eager: true})

describe('shared visual language', () => {
  it('keeps approved icon artwork and library imports behind Icon', () => {
    for (const [path, source] of Object.entries(sources)) {
      if (!path.endsWith('/Icon.tsx')) expect(source, path).not.toMatch(/<(?:svg|path|polygon)\b/)
      if (!path.endsWith('/Icon.tsx')) expect(source, path).not.toMatch(/from ['"]lucide-react/)
    }
    const iconSource = Object.entries(sources).find(([path]) => path.endsWith('/Icon.tsx'))?.[1] ?? ''
    const approved = [...iconSource.matchAll(/^\s+(nav_\w+):/gm)].map(match => match[1])
    expect(approved).toEqual(['nav_watching', 'nav_bookmark', 'nav_check', 'nav_history'])
  })

  it('routes form controls and Base UI imports through shared primitives', () => {
    for (const [path, source] of Object.entries(sources)) {
      if (path.includes('/ui/') || path.includes('/primitives/')) continue
      expect(source, path).not.toMatch(/<(?:input|textarea|select)\b/)
      expect(source, path).not.toMatch(/from ['"]@base-ui\//)
    }
  })
})
