import createClient from 'openapi-fetch'
import type { paths, components } from '@/api/generated/schema'

type ErrorModel = components['schemas']['ErrorModel']

export class ApiError extends Error {
  status: number
  detail?: string

  constructor(status: number, message: string, detail?: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }
}

export const rawClient = createClient<paths>({
  baseUrl: '',
  credentials: 'same-origin',
})

function toApiError(response: Response, error?: ErrorModel): ApiError {
  const firstDetail = error?.errors?.[0]?.message
  const detail = firstDetail || error?.detail || error?.title || `请求失败 (${response.status})`
  return new ApiError(response.status, detail, error?.detail)
}

export function unwrap<T>(result: { data?: T; error?: ErrorModel; response: Response }): T {
  if (result.error !== undefined || !result.response.ok) {
    throw toApiError(result.response, result.error)
  }
  return result.data as T
}

export const api = {
  // Auth
  async getAuthStatus() {
    return unwrap(await rawClient.GET('/api/v1/auth/status'))
  },
  async setupAdmin(body: { username: string; password: string }) {
    return unwrap(await rawClient.POST('/api/v1/auth/setup', { body }))
  },
  async login(body: { username: string; password: string }) {
    return unwrap(await rawClient.POST('/api/v1/auth/login', { body }))
  },
  async logout() {
    return unwrap(await rawClient.POST('/api/v1/auth/logout'))
  },
  async changePassword(body: { current_password: string; new_password: string }) {
    return unwrap(await rawClient.POST('/api/v1/auth/password', { body }))
  },
  async listAPITokens() {
    return unwrap(await rawClient.GET('/api/v1/auth/tokens'))
  },
  async createAPIToken(body: { name: string; scope: 'read_only' | 'read_write' }) {
    return unwrap(await rawClient.POST('/api/v1/auth/tokens', { body }))
  },
  async revokeAPIToken(id: string) {
    return unwrap(await rawClient.DELETE('/api/v1/auth/tokens/{id}', { params: { path: { id } } }))
  },

  // Settings
  async getSettings() {
    return unwrap(await rawClient.GET('/api/v1/settings'))
  },
  async updateSettings(body: components['schemas']['UpdateSettingsInputBody']) {
    return unwrap(await rawClient.PUT('/api/v1/settings', { body }))
  },

  // Works & Library
  async listWorks(query: {
    status?: '' | 'wish' | 'watching' | 'completed' | 'on_hold' | 'dropped'
    media_status?: '' | 'in_library' | 'missing' | 'ambiguous' | 'unknown'
    q?: string
    page?: number
    page_size?: number
  }) {
    return unwrap(await rawClient.GET('/api/v1/works', { params: { query } }))
  },
  async recommendWishWorks(limit = 3) {
    return unwrap(await rawClient.GET('/api/v1/works/recommendations', { params: { query: { limit } } }))
  },
  async getWorkDetail(id: string, refreshEpisodes = false) {
    return unwrap(
      await rawClient.GET('/api/v1/works/{id}', {
        params: { path: { id }, query: { refresh_episodes: refreshEpisodes } },
      }),
    )
  },
  async setWorkStatus(id: string, status: 'wish' | 'watching' | 'completed' | 'on_hold' | 'dropped') {
    return unwrap(
      await rawClient.PUT('/api/v1/works/{id}/status', {
        params: { path: { id } },
        body: { status },
      }),
    )
  },
  async setWorkStatusBySubject(
    subjectId: number,
    body: components['schemas']['SetWorkStatusBySubjectInputBody'],
  ) {
    return unwrap(
      await rawClient.PUT('/api/v1/works/by-subject/{subject_id}/status', {
        params: { path: { subject_id: subjectId } },
        body,
      }),
    )
  },
  async setEpisodeStatus(
    workId: string,
    episodeId: string,
    status: 'uncollected' | 'wish' | 'completed' | 'dropped',
  ) {
    return unwrap(
      await rawClient.PUT('/api/v1/works/{id}/episodes/{episode_id}', {
        params: { path: { id: workId, episode_id: episodeId } },
        body: { status },
      }),
    )
  },
  async markEpisodesUpTo(workId: string, upToSort: number) {
    return unwrap(
      await rawClient.POST('/api/v1/works/{id}/episodes/mark-up-to', {
        params: { path: { id: workId } },
        body: { up_to_sort: upToSort },
      }),
    )
  },
  async searchBangumi(q: string, page = 1) {
    return unwrap(await rawClient.GET('/api/v1/search/bangumi', { params: { query: { q, page } } }))
  },

  // Footprints
  async listFootprints(query: { year?: number; month?: number; work_id?: string }) {
    return unwrap(await rawClient.GET('/api/v1/footprints', { params: { query } }))
  },
  async createFootprint(body: { work_id: string; occurred_date: string }) {
    return unwrap(await rawClient.POST('/api/v1/footprints', { body }))
  },
  async updateFootprintDate(id: string, occurred_date: string) {
    return unwrap(
      await rawClient.PATCH('/api/v1/footprints/{id}', {
        params: { path: { id } },
        body: { occurred_date },
      }),
    )
  },
  async deleteFootprint(id: string) {
    return unwrap(await rawClient.DELETE('/api/v1/footprints/{id}', { params: { path: { id } } }))
  },

  // Resources
  async inspectResource(body: { source_url?: string | null; title?: string | null }) {
    return unwrap(await rawClient.POST('/api/v1/resources/inspect', { body }))
  },
  async replaceWorkResource(
    workId: string,
    body: components['schemas']['ReplaceWorkResourceInputBody'],
  ) {
    return unwrap(
      await rawClient.PUT('/api/v1/works/{id}/resource', {
        params: { path: { id: workId } },
        body,
      }),
    )
  },

  // Bangumi integration & Jobs
  async getBangumiStatus() {
    return unwrap(await rawClient.GET('/api/v1/integrations/bangumi'))
  },
  async configureBangumi(token: string) {
    return unwrap(await rawClient.PUT('/api/v1/integrations/bangumi', { body: { token } }))
  },
  async disconnectBangumi() {
    return unwrap(await rawClient.DELETE('/api/v1/integrations/bangumi'))
  },
  async triggerBangumiSync() {
    return unwrap(await rawClient.POST('/api/v1/integrations/bangumi/sync'))
  },
  async listJobs(limit = 30) {
    return unwrap(await rawClient.GET('/api/v1/jobs', { params: { query: { limit } } }))
  },

  // Emby & TMDB integrations
  async getEmbyStatus() {
    return unwrap(await rawClient.GET('/api/v1/integrations/emby'))
  },
  async configureEmby(body: components['schemas']['ConfigureEmbyInputBody']) {
    return unwrap(await rawClient.PUT('/api/v1/integrations/emby', { body }))
  },
  async disconnectEmby() {
    return unwrap(await rawClient.DELETE('/api/v1/integrations/emby'))
  },
  async rotateEmbyWebhookSecret() {
    return unwrap(await rawClient.POST('/api/v1/integrations/emby/webhook-secret/rotate'))
  },
  async listEmbyLibraries() {
    return unwrap(await rawClient.GET('/api/v1/integrations/emby/libraries'))
  },
  async listEmbyUsers() {
    return unwrap(await rawClient.GET('/api/v1/integrations/emby/users'))
  },
  async triggerEmbySync() {
    return unwrap(await rawClient.POST('/api/v1/integrations/emby/sync'))
  },
  async triggerEmbyWatchPoll() {
    return unwrap(await rawClient.POST('/api/v1/integrations/emby/watch-poll'))
  },
  async getTMDBStatus() {
    return unwrap(await rawClient.GET('/api/v1/integrations/tmdb'))
  },
  async configureTMDB(api_key: string) {
    return unwrap(await rawClient.PUT('/api/v1/integrations/tmdb', { body: { api_key } }))
  },
  async disconnectTMDB() {
    return unwrap(await rawClient.DELETE('/api/v1/integrations/tmdb'))
  },
  async listEmbyCatalogItems(query: { kind?: '' | 'movie' | 'series'; q?: string; limit?: number }) {
    return unwrap(await rawClient.GET('/api/v1/emby/items', { params: { query } }))
  },
  async listEmbySeriesSeasons(seriesId: string) {
    return unwrap(
      await rawClient.GET('/api/v1/emby/series/{series_id}/seasons', {
        params: { path: { series_id: seriesId } },
      }),
    )
  },
  async listEmbySeasonEpisodes(seasonId: string) {
    return unwrap(
      await rawClient.GET('/api/v1/emby/seasons/{season_id}/episodes', {
        params: { path: { season_id: seasonId } },
      }),
    )
  },
  async setWorkMediaBindings(
    workId: string,
    bindings: components['schemas']['ManualMediaBindingDTO'][],
  ) {
    return unwrap(
      await rawClient.PUT('/api/v1/works/{id}/media-bindings', {
        params: { path: { id: workId } },
        body: { bindings },
      }),
    )
  },
  async deleteWorkMediaBinding(workId: string, bindingId: string) {
    return unwrap(
      await rawClient.DELETE('/api/v1/works/{id}/media-bindings/{binding_id}', {
        params: { path: { id: workId, binding_id: bindingId } },
      }),
    )
  },
  async setWorkTMDBOverride(workId: string, target: string) {
    return unwrap(
      await rawClient.PUT('/api/v1/works/{id}/tmdb', {
        params: { path: { id: workId } },
        body: { target },
      }),
    )
  },

  // Backup
  async exportBackup() {
    return unwrap(await rawClient.GET('/api/v1/backup/export'))
  },
  async restoreBackup(body: components['schemas']['BackupDocument']) {
    return unwrap(await rawClient.POST('/api/v1/backup/restore', { body }))
  },
}
