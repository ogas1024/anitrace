import { requestJson } from './client'

export interface IntegrationStatus {
  provider: 'bangumi' | 'emby'
  configured: boolean
  state: 'not_configured' | 'ready' | 'syncing' | 'error'
  last_attempt_at: string | null
  last_success_at: string | null
  error_code: string | null
  account_label: string | null
  has_collection_snapshot: boolean
}
export const integrationsQuery = {
  queryKey: ['integrations'],
  queryFn: ({signal}: {signal: AbortSignal}) => requestJson<IntegrationStatus[]>('/integrations', {signal}),
  retry: false,
}
