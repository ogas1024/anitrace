import { createContext, useContext } from 'react'

interface AuthContextValue {
  signIn: (username: string, password: string) => Promise<void>
  signOut: () => Promise<void>
}
export const AuthContext = createContext<AuthContextValue | null>(null)
export function useAuth() {
  const value = useContext(AuthContext)
  if (!value) throw new Error('AuthBoundary is required')
  return value
}

export function safeNext(value: string | null): string {
  return value && /^\/(library(?:\/|$)|subjects\/|settings(?:\?|$)|search(?:\?|$)|history(?:\?|$))/.test(value)
    && !/[\\\r\n]/.test(value) ? value : '/library/watching'
}
