import { afterEach, describe, expect, it, vi } from 'vitest'

afterEach(() => { vi.unstubAllEnvs(); vi.resetModules() })

describe('explicit loopback demo build boundary', () => {
  it('never enables demo credentials in a production build', async () => {
    vi.stubEnv('DEV', false)
    vi.stubEnv('VITE_ANITRACE_DEMO', '1')
    vi.resetModules()
    expect((await import('./mode')).isDemoMode).toBe(false)
  })
  it('requires an explicit development opt-in', async () => {
    vi.stubEnv('DEV', true)
    vi.stubEnv('VITE_ANITRACE_DEMO', '')
    vi.resetModules()
    expect((await import('./mode')).isDemoMode).toBe(false)
  })
  it('retains the separately selected local reference', async () => {
    vi.stubEnv('DEV', true)
    vi.stubEnv('VITE_ANITRACE_DEMO', '1')
    vi.resetModules()
    expect((await import('./mode')).isDemoMode).toBe(true)
  })
})
