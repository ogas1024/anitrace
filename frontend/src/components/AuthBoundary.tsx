import { Button } from './ui/Button'
import { useEffect } from 'react'
import type { ReactNode } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Navigate, useLocation } from 'react-router-dom'
import { getSession, login, logout } from '../api/auth'
import { ApiError, sessionExpiredEvent, setCsrfToken } from '../api/client'
import { isDemoMode } from '../api/mode'
import { AuthContext, safeNext } from '../auth'

export function AuthBoundary({children, loginPage}: {children: ReactNode; loginPage: ReactNode}) {
  const client = useQueryClient()
  const location = useLocation()
  const session = useQuery({queryKey: ['session'], queryFn: async ({signal}) => {
    try { return await getSession(signal) }
    catch (reason) {
      if (!(reason instanceof ApiError && reason.status === 401)) throw reason
      setCsrfToken(null)
      await client.cancelQueries({predicate: query => query.queryKey[0] !== 'session'})
      client.removeQueries({predicate: query => query.queryKey[0] !== 'session'})
      return null
    }
  },
    enabled: !isDemoMode, retry: false, staleTime: Infinity, refetchOnWindowFocus: false})
  const authenticated = session.data?.authenticated === true
  async function clearSession() {
    setCsrfToken(null)
    client.setQueryData(['session'], null)
    await client.cancelQueries()
    client.removeQueries({predicate: query => query.queryKey[0] !== 'session'})
  }
  useEffect(() => {
    function expired() { void clearSession() }
    window.addEventListener(sessionExpiredEvent, expired)
    return () => window.removeEventListener(sessionExpiredEvent, expired)
  }, [client])
  const context = {
    async signIn(username: string, password: string) {
      // Cancel old reads before accepting a new authenticated session.
      await client.cancelQueries()
      const value = await login(username, password)
      client.removeQueries({predicate: query => query.queryKey[0] !== 'session'})
      client.setQueryData(['session'], value)
    },
    async signOut() { await logout(); await clearSession() },
  }
  if (isDemoMode) return <>{children}</>
  let content: ReactNode
  if (session.isPending && !authenticated) content = <div className="page-message" role="status">正在确认登录状态…</div>
  else if (session.isError && !(session.error instanceof ApiError && session.error.status === 401) && !authenticated) {
    content = <div className="page-message" role="alert"><h1>暂时无法连接</h1><p>{session.error.message}</p><Button variant="secondary" className="button secondary" onClick={() => void session.refetch()}>重试</Button></div>
  } else if (!authenticated) {
    content = location.pathname === '/login' ? loginPage : <Navigate to={`/login?next=${encodeURIComponent(location.pathname + location.search)}`} replace />
  } else content = location.pathname === '/login' ? <Navigate to={safeNext(new URLSearchParams(location.search).get('next'))} replace /> : children
  return <AuthContext.Provider value={context}>{content}</AuthContext.Provider>
}
