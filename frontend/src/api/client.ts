export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly requestId: string | null

  constructor(status: number, code: string, message: string, requestId: string | null = null) {
    super(message)
    this.status = status
    this.code = code
    this.requestId = requestId
  }
}

export async function requestJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api/v1${path}`, {
      ...init,
      credentials: 'omit',
      signal: init.signal ?? AbortSignal.timeout(15_000),
      headers: {
        'Content-Type': 'application/json',
        // Local example only. P0 must replace this with session/CSRF handling.
        'X-AniTrace-Demo': '1',
        ...init.headers,
      },
    })
  } catch {
    throw new ApiError(0, 'NETWORK_ERROR', '请求未完成，请检查本地服务；保存结果请刷新后确认。')
  }

  const body = await response.json().catch(() => null)
  if (!response.ok) {
    const error = body?.error
    throw new ApiError(
      response.status,
      typeof error?.code === 'string' ? error.code : 'HTTP_ERROR',
      typeof error?.message === 'string' ? error.message : '操作未完成，请稍后重试。',
      typeof error?.request_id === 'string' ? error.request_id : null,
    )
  }
  if (body === null) {
    throw new ApiError(response.status, 'INVALID_RESPONSE', '响应无法读取，请刷新确认保存结果。')
  }
  return body as T
}
