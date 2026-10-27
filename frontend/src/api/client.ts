import { isDemoMode } from './mode'

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly requestId: string | null
  readonly operationId: string | null

  constructor(status: number, code: string, message: string, requestId: string | null = null, operationId: string | null = null) {
    super(message)
    this.status = status
    this.code = code
    this.requestId = requestId
    this.operationId = operationId
  }
}

let csrfToken: string | null = null
export function setCsrfToken(value: string | null) { csrfToken = value }
export const sessionExpiredEvent = 'anitrace-session-expired'

export async function requestJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  headers.set('Content-Type', 'application/json')
  if (isDemoMode) headers.set('X-AniTrace-Demo', '1')
  const method = (init.method ?? 'GET').toUpperCase()
  if (!isDemoMode && csrfToken && !['GET', 'HEAD', 'OPTIONS'].includes(method)) {
    headers.set('X-CSRF-Token', csrfToken)
  }
  const timeout = AbortSignal.timeout(15_000)
  let response: Response
  try {
    response = await fetch(`/api/v1${path}`, {
      ...init,
      credentials: isDemoMode ? 'omit' : 'same-origin',
      signal: init.signal ? AbortSignal.any([init.signal, timeout]) : timeout,
      headers,
    })
  } catch {
    throw new ApiError(0, 'NETWORK_ERROR', '请求未完成，请检查连接；保存结果请刷新后确认。')
  }
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null)
    const error = readError(body)
    if (response.status === 401 && !isDemoMode && path !== '/auth/login' && path !== '/auth/session') {
      csrfToken = null
      if (typeof window !== 'undefined') window.dispatchEvent(new Event(sessionExpiredEvent))
    }
    throw new ApiError(response.status, error.code, error.message, error.requestId, error.operationId)
  }
  if (response.status === 204) return undefined as T
  const body: unknown = await response.json().catch(() => null)
  if (body === null) {
    throw new ApiError(response.status, 'INVALID_RESPONSE', '响应无法读取，请刷新确认保存结果。')
  }
  return body as T
}

function readError(body: unknown) {
  const fallback = {code: 'HTTP_ERROR', message: '操作未完成，请稍后重试。', requestId: null as string | null, operationId: null as string | null}
  if (!body || typeof body !== 'object' || !('error' in body)) return fallback
  const error = body.error
  if (!error || typeof error !== 'object') return fallback
  return {
    code: 'code' in error && typeof error.code === 'string' ? error.code : fallback.code,
    message: 'message' in error && typeof error.message === 'string' ? error.message : fallback.message,
    operationId: 'operation_id' in error && typeof error.operation_id === 'string' ? error.operation_id : null,
    requestId: 'request_id' in error && typeof error.request_id === 'string' ? error.request_id : null,
  }
}
