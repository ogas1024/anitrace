import { ApiError, requestJson, setCsrfToken } from './client'

export interface Session {authenticated: true; csrf_token: string}

function acceptSession(value: Session): Session {
  if (value.authenticated !== true || typeof value.csrf_token !== 'string' || !value.csrf_token) {
    throw new ApiError(200, 'INVALID_RESPONSE', '会话响应无法读取，请重新登录。')
  }
  setCsrfToken(value.csrf_token)
  return value
}
export async function getSession(signal: AbortSignal) {
  return acceptSession(await requestJson<Session>('/auth/session', {signal}))
}
export async function login(username: string, password: string) {
  return acceptSession(await requestJson<Session>('/auth/login', {method: 'POST', body: JSON.stringify({username, password})}))
}
export async function logout() {
  await requestJson<void>('/auth/logout', {method: 'POST'})
  setCsrfToken(null)
}
