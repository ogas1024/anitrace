import * as React from 'react'
import { Link, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, ApiError } from '@/api/client'
import { EmbyBindingModal } from '@/components/EmbyBindingModal'
import { Icon } from '@/components/Icon'
import { MediaStatusBadge } from '@/components/MediaStatusBadge'
import { PosterImage } from '@/components/PosterImage'
import { ResourceEditorSection } from '@/components/ResourceEditorSection'
import { useToast } from '@/components/Toast'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  buildBangumiURL,
  buildTMDBURL,
  COLLECTION_STATUS_LABELS,
  COLLECTION_STATUS_ORDER,
  displayTitle,
  formatEpisodeSort,
  isValidCollectionStatus,
  type CollectionStatus,
  type Episode,
  type EpisodeStatus,
  type WorkDetail,
} from '@/lib/domain'
import { cn } from '@/lib/utils'

export function WorkDetailPage() {
  const { id = '' } = useParams<{ id: string }>()
  const queryClient = useQueryClient()
  const { notify } = useToast()

  const [summaryExpanded, setSummaryExpanded] = React.useState(false)
  const [upToInput, setUpToInput] = React.useState('')
  const [bindingModalOpen, setBindingModalOpen] = React.useState(false)
  const [tmdbEditing, setTmdbEditing] = React.useState(false)
  const [tmdbDraft, setTmdbDraft] = React.useState('')

  const detailQueryKey = ['work-detail', id] as const

  const detailQuery = useQuery({
    queryKey: detailQueryKey,
    enabled: Boolean(id),
    queryFn: () => api.getWorkDetail(id, false),
  })

  const settingsQuery = useQuery({
    queryKey: ['settings'],
    queryFn: api.getSettings,
    staleTime: 60_000,
  })
  const showRating = Boolean(settingsQuery.data?.show_bangumi_rating)

  // Refresh episodes from Bangumi on demand.
  const refreshEpisodesMutation = useMutation({
    mutationFn: () => api.getWorkDetail(id, true),
    onSuccess: (fresh) => {
      queryClient.setQueryData(detailQueryKey, fresh)
      notify('章节列表已刷新', 'success')
    },
    onError: (err) => {
      notify(err instanceof ApiError ? err.message : '刷新章节失败', 'error')
    },
  })

  // 0ms optimistic collection status update.
  const statusMutation = useMutation({
    mutationFn: (next: CollectionStatus) => api.setWorkStatus(id, next),
    onMutate: async (next) => {
      await queryClient.cancelQueries({ queryKey: detailQueryKey })
      const prev = queryClient.getQueryData<WorkDetail>(detailQueryKey)
      if (prev) {
        queryClient.setQueryData<WorkDetail>(detailQueryKey, {
          ...prev,
          work: { ...prev.work, status: next },
        })
      }
      notify(`状态已切为「${COLLECTION_STATUS_LABELS[next]}」`, 'success')
      return { prev }
    },
    onError: (err, _next, ctx) => {
      if (ctx?.prev) queryClient.setQueryData(detailQueryKey, ctx.prev)
      notify(err instanceof ApiError ? err.message : '状态切换失败，已回滚', 'error')
    },
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: detailQueryKey })
      void queryClient.invalidateQueries({ queryKey: ['works'] })
      void queryClient.invalidateQueries({ queryKey: ['footprints'] })
    },
  })

  // 0ms optimistic single episode toggle.
  const episodeMutation = useMutation({
    mutationFn: ({ episode, next }: { episode: Episode; next: EpisodeStatus }) =>
      api.setEpisodeStatus(id, episode.id, next),
    onMutate: async ({ episode, next }) => {
      await queryClient.cancelQueries({ queryKey: detailQueryKey })
      const prev = queryClient.getQueryData<WorkDetail>(detailQueryKey)
      if (prev) {
        const nextEpisodes = (prev.episodes ?? []).map((ep) =>
          ep.id === episode.id ? { ...ep, status: next } : ep,
        )
        const mainEps = nextEpisodes.filter((ep) => ep.ep_type === 0)
        const mainWatched = mainEps.filter((ep) => ep.status === 'completed').length
        queryClient.setQueryData<WorkDetail>(detailQueryKey, {
          ...prev,
          episodes: nextEpisodes,
          main_episodes_total: mainEps.length,
          main_episodes_watched: mainWatched,
          all_main_episodes_watched: mainEps.length > 0 && mainWatched >= mainEps.length,
          work: { ...prev.work, watched_episodes: mainWatched },
        })
      }
      return { prev }
    },
    onError: (err, _vars, ctx) => {
      if (ctx?.prev) queryClient.setQueryData(detailQueryKey, ctx.prev)
      notify(err instanceof ApiError ? err.message : '更新章节状态失败，已回滚', 'error')
    },
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: detailQueryKey })
      void queryClient.invalidateQueries({ queryKey: ['works'] })
      void queryClient.invalidateQueries({ queryKey: ['footprints'] })
    },
  })

  // Batch "mark episodes up to N".
  const markUpToMutation = useMutation({
    mutationFn: (upToSort: number) => api.markEpisodesUpTo(id, upToSort),
    onSuccess: async (_res, upToSort) => {
      notify(`已标记看到第 ${formatEpisodeSort(upToSort)} 集`, 'success')
      setUpToInput('')
      await queryClient.invalidateQueries({ queryKey: detailQueryKey })
      await queryClient.invalidateQueries({ queryKey: ['works'] })
      await queryClient.invalidateQueries({ queryKey: ['footprints'] })
    },
    onError: (err) => {
      notify(err instanceof ApiError ? err.message : '批量标记失败', 'error')
    },
  })

  const deleteBindingMutation = useMutation({
    mutationFn: (bindingId: string) => api.deleteWorkMediaBinding(id, bindingId),
    onSuccess: async () => {
      notify('已移除 Emby 绑定', 'success')
      await queryClient.invalidateQueries({ queryKey: detailQueryKey })
      await queryClient.invalidateQueries({ queryKey: ['works'] })
    },
    onError: (err) => {
      notify(err instanceof ApiError ? err.message : '移除绑定失败', 'error')
    },
  })

  const tmdbMutation = useMutation({
    mutationFn: (target: string) => api.setWorkTMDBOverride(id, target),
    onSuccess: async () => {
      notify('TMDB 目标已更新', 'success')
      setTmdbEditing(false)
      await queryClient.invalidateQueries({ queryKey: detailQueryKey })
    },
    onError: (err) => {
      notify(err instanceof ApiError ? err.message : '更新 TMDB 失败', 'error')
    },
  })

  if (detailQuery.isPending) {
    return (
      <div className="space-y-5">
        <div className="h-64 animate-pulse rounded-2xl bg-[var(--panel)]" />
        <div className="h-44 animate-pulse rounded-2xl bg-[var(--panel)]" />
      </div>
    )
  }

  if (detailQuery.isError || !detailQuery.data) {
    return (
      <div className="space-y-4 rounded-2xl border border-[var(--error)]/30 bg-[var(--error-bg)] p-6 text-sm text-[var(--error)]">
        <p>
          加载作品详情失败：
          {detailQuery.error instanceof Error ? detailQuery.error.message : '作品不存在'}
        </p>
        <Link to="/library/watching" className="inline-block underline">
          返回收藏墙
        </Link>
      </div>
    )
  }

  const detail = detailQuery.data
  const { work, resource } = detail
  const episodes = detail.episodes ?? []
  const bindings = detail.media_bindings ?? []
  const title = displayTitle(work)
  const currentStatus = isValidCollectionStatus(work.status) ? work.status : null
  const mainEpisodes = episodes.filter((ep) => ep.ep_type === 0)
  const spEpisodes = episodes.filter((ep) => ep.ep_type !== 0)
  const tmdbTarget = work.tmdb_override || work.tmdb_resolved || ''
  const tmdbURL = buildTMDBURL(tmdbTarget)

  const handleEpisodeClick = (ep: Episode) => {
    const next: EpisodeStatus = ep.status === 'completed' ? 'uncollected' : 'completed'
    episodeMutation.mutate({ episode: ep, next })
  }

  return (
    <div className="space-y-6">
      <div>
        <Link
          to={currentStatus ? `/library/${currentStatus}` : '/library/watching'}
          className="inline-flex items-center gap-1.5 text-xs text-[var(--muted)] hover:text-[var(--fg)]"
        >
          <Icon name="back" size={14} />
          返回{currentStatus ? COLLECTION_STATUS_LABELS[currentStatus] : '收藏墙'}
        </Link>
      </div>

      {/* Hero section */}
      <section className="relative overflow-hidden rounded-2xl border border-[var(--line)] bg-[var(--panel)] p-5 sm:p-7">
        <div className="flex flex-col gap-6 sm:flex-row">
          <div className="w-36 shrink-0 overflow-hidden rounded-xl border border-[var(--line)] sm:w-44">
            <PosterImage src={work.image_url} title={title} />
          </div>

          <div className="min-w-0 flex-1 space-y-4">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <MediaStatusBadge status={work.media_status} showUnknown />
                {work.air_date ? (
                  <span className="text-xs text-[var(--muted)]">{work.air_date}</span>
                ) : null}
                {detail.main_episodes_total > 0 ? (
                  <span className="text-xs text-[var(--muted)]">
                    · 已看 {detail.main_episodes_watched}/{detail.main_episodes_total} 集
                  </span>
                ) : work.total_episodes > 0 ? (
                  <span className="text-xs text-[var(--muted)]">· 共 {work.total_episodes} 集</span>
                ) : null}
                {showRating && work.score && work.score > 0 ? (
                  <span className="inline-flex items-center gap-1 text-xs text-[var(--accent)]">
                    <Icon name="star" size={12} />
                    {work.score.toFixed(1)}
                    {work.rank && work.rank > 0 ? ` (#${work.rank})` : ''}
                  </span>
                ) : null}
              </div>

              <h1 className="mt-2 text-2xl font-semibold tracking-tight text-[var(--fg)] sm:text-3xl">
                {title}
              </h1>
              {work.name && work.name !== title ? (
                <p className="mt-1 text-sm text-[var(--muted)]">{work.name}</p>
              ) : null}
            </div>

            {work.summary ? (
              <div>
                <p
                  className={cn(
                    'whitespace-pre-line text-sm leading-relaxed text-[var(--muted)]',
                    !summaryExpanded && 'line-clamp-4',
                  )}
                >
                  {work.summary}
                </p>
                {work.summary.length > 160 ? (
                  <button
                    type="button"
                    onClick={() => setSummaryExpanded((v) => !v)}
                    className="mt-1 text-xs text-[var(--accent)] hover:underline cursor-pointer"
                  >
                    {summaryExpanded ? '收起简介' : '展开简介'}
                  </button>
                ) : null}
              </div>
            ) : null}

            {/* Five-state optimistic switcher */}
            <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Bangumi 收藏状态">
              {COLLECTION_STATUS_ORDER.map((st) => (
                <Button
                  key={st}
                  size="sm"
                  variant={currentStatus === st ? 'primary' : 'secondary'}
                  onClick={() => statusMutation.mutate(st)}
                >
                  {COLLECTION_STATUS_LABELS[st]}
                </Button>
              ))}
            </div>

            {/* External links (Bangumi + TMDB override) */}
            <div className="flex flex-wrap items-center gap-3 pt-1 text-xs text-[var(--muted)]">
              <a
                href={buildBangumiURL(work.bangumi_subject_id)}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 hover:text-[var(--fg)]"
              >
                <span>Bangumi #{work.bangumi_subject_id}</span>
                <Icon name="external" size={12} />
              </a>

              {tmdbURL ? (
                <a
                  href={tmdbURL}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 hover:text-[var(--fg)]"
                >
                  <span>
                    TMDB ({tmdbTarget})
                    {work.tmdb_override ? ' · 手动' : ''}
                  </span>
                  <Icon name="external" size={12} />
                </a>
              ) : (
                <span className="text-[var(--subtle)]">TMDB 未关联</span>
              )}

              <button
                type="button"
                onClick={() => {
                  setTmdbDraft(work.tmdb_override ?? work.tmdb_resolved ?? '')
                  setTmdbEditing((v) => !v)
                }}
                className="text-[var(--accent)] hover:underline cursor-pointer"
              >
                {tmdbEditing ? '取消' : '修正 TMDB'}
              </button>
            </div>

            {tmdbEditing ? (
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  tmdbMutation.mutate(tmdbDraft.trim())
                }}
                className="flex max-w-md items-center gap-2 pt-1"
              >
                <Input
                  value={tmdbDraft}
                  onChange={(e) => setTmdbDraft(e.target.value)}
                  placeholder="例如 tv:13916 或 https://www.themoviedb.org/tv/13916（留空恢复自动）"
                  className="h-9 text-xs"
                />
                <Button type="submit" size="sm" variant="primary" disabled={tmdbMutation.isPending}>
                  保存
                </Button>
              </form>
            ) : null}
          </div>
        </div>
      </section>

      {/* Completion prompt when watching & all main episodes watched (D10) */}
      {currentStatus === 'watching' && detail.all_main_episodes_watched ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[var(--ok)]/30 bg-[var(--ok-bg)] px-5 py-3.5">
          <div className="flex items-center gap-2 text-sm text-[var(--ok)]">
            <Icon name="sparkles" size={17} />
            <span>全部正篇章节已看完，要将这部作品标为「看过」吗？</span>
          </div>
          <Button
            size="sm"
            variant="primary"
            onClick={() => statusMutation.mutate('completed')}
          >
            标为看过
          </Button>
        </div>
      ) : null}

      {/* Lightweight Episode Grid */}
      <section className="rounded-2xl border border-[var(--line)] bg-[var(--panel)] p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <h2 className="text-base font-semibold text-[var(--fg)]">章节进度</h2>
            <span className="text-xs text-[var(--muted)]">点击集格即刻切换已看/未看</span>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {mainEpisodes.length > 0 ? (
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  const num = Number.parseFloat(upToInput)
                  if (Number.isNaN(num) || num <= 0) return
                  markUpToMutation.mutate(num)
                }}
                className="flex items-center gap-1.5"
              >
                <Input
                  type="number"
                  step="any"
                  min="0.1"
                  value={upToInput}
                  onChange={(e) => setUpToInput(e.target.value)}
                  placeholder="看到第 N 集"
                  aria-label="看到第 N 集"
                  className="h-8 w-28 text-xs"
                />
                <Button
                  type="submit"
                  size="sm"
                  variant="subtle"
                  disabled={!upToInput.trim() || markUpToMutation.isPending}
                >
                  批量标看
                </Button>
              </form>
            ) : null}

            <Button
              size="sm"
              variant="ghost"
              disabled={refreshEpisodesMutation.isPending}
              onClick={() => refreshEpisodesMutation.mutate()}
            >
              <Icon
                name="refresh"
                size={14}
                className={refreshEpisodesMutation.isPending ? 'animate-spin' : undefined}
              />
              刷新章节
            </Button>
          </div>
        </div>

        {episodes.length === 0 ? (
          <p className="mt-4 text-xs text-[var(--muted)]">
            暂无本地缓存章节。点击右上角「刷新章节」从 Bangumi 拉取。
          </p>
        ) : (
          <div className="mt-4 space-y-4">
            {mainEpisodes.length > 0 ? (
              <div>
                <h3 className="mb-2 text-xs font-medium text-[var(--muted)]">
                  正篇 ({detail.main_episodes_watched}/{detail.main_episodes_total})
                </h3>
                <div className="grid grid-cols-6 gap-2 sm:grid-cols-10 md:grid-cols-12">
                  {mainEpisodes.map((ep) => {
                    const watched = ep.status === 'completed'
                    const epTitle = ep.name_cn || ep.name || `第 ${formatEpisodeSort(ep.sort)} 集`
                    return (
                      <button
                        key={ep.id}
                        type="button"
                        title={`EP ${formatEpisodeSort(ep.sort)} · ${epTitle}${ep.air_date ? ` (${ep.air_date})` : ''}`}
                        aria-pressed={watched}
                        onClick={() => handleEpisodeClick(ep)}
                        className={cn(
                          'flex h-10 items-center justify-center rounded-lg border text-xs font-medium transition-colors cursor-pointer active:scale-95',
                          watched
                            ? 'border-transparent bg-[var(--accent)] text-[var(--primary-ink)]'
                            : 'border-[var(--line)] bg-[var(--input)] text-[var(--muted)] hover:border-[var(--line-strong)] hover:text-[var(--fg)]',
                        )}
                      >
                        {formatEpisodeSort(ep.sort)}
                      </button>
                    )
                  })}
                </div>
              </div>
            ) : null}

            {spEpisodes.length > 0 ? (
              <div>
                <h3 className="mb-2 text-xs font-medium text-[var(--muted)]">SP / 特别篇</h3>
                <div className="grid grid-cols-6 gap-2 sm:grid-cols-10 md:grid-cols-12">
                  {spEpisodes.map((ep) => {
                    const watched = ep.status === 'completed'
                    const epTitle = ep.name_cn || ep.name || `SP ${formatEpisodeSort(ep.sort)}`
                    return (
                      <button
                        key={ep.id}
                        type="button"
                        title={`SP ${formatEpisodeSort(ep.sort)} · ${epTitle}`}
                        aria-pressed={watched}
                        onClick={() => handleEpisodeClick(ep)}
                        className={cn(
                          'flex h-9 items-center justify-center rounded-lg border text-[11px] font-medium transition-colors cursor-pointer active:scale-95',
                          watched
                            ? 'border-transparent bg-[var(--accent)]/85 text-[var(--primary-ink)]'
                            : 'border-[var(--line)] bg-[var(--input)] text-[var(--muted)] hover:border-[var(--line-strong)] hover:text-[var(--fg)]',
                        )}
                      >
                        SP{formatEpisodeSort(ep.sort)}
                      </button>
                    )
                  })}
                </div>
              </div>
            ) : null}
          </div>
        )}
      </section>

      {/* Bottom 2-column grid: Resource Note (wider) + Emby Media Bindings */}
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.45fr)_minmax(0,1fr)]">
        <ResourceEditorSection workId={work.id} searchQuery={title} resource={resource} />

        <section className="rounded-2xl border border-[var(--line)] bg-[var(--panel)] p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Icon name="media" size={17} className="text-[var(--muted)]" />
              <h2 className="text-base font-semibold text-[var(--fg)]">Emby 媒体库关联</h2>
            </div>
            <Button size="sm" variant="subtle" onClick={() => setBindingModalOpen(true)}>
              <Icon name="link" size={14} />
              关联 Emby
            </Button>
          </div>

          <div className="mt-3 flex items-center gap-2 text-xs text-[var(--muted)]">
            <span>入库状态：</span>
            <MediaStatusBadge status={work.media_status} showUnknown />
          </div>

          {bindings.length === 0 ? (
            <p className="mt-4 text-xs text-[var(--muted)]">
              暂无 Emby 绑定。同步 Emby 库后会自动按内置映射与集日期锚点匹配，也可点右上角「关联 Emby」手动绑定（含 Season 00 与分部区间）。
            </p>
          ) : (
            <ul className="mt-4 space-y-2">
              {bindings.map((b) => {
                const seasonText =
                  b.kind === 'movie'
                    ? '电影'
                    : b.season_number === 0
                      ? 'Season 00 (Specials)'
                      : b.season_number != null
                        ? `Season ${String(b.season_number).padStart(2, '0')}`
                        : '季'
                const rangeText =
                  b.episode_start != null || b.episode_end != null
                    ? ` · EP ${b.episode_start ?? 1}–${b.episode_end ?? '末'}`
                    : ''
                return (
                  <li
                    key={b.id}
                    className="flex items-start justify-between gap-2 rounded-xl bg-[var(--input)] p-3 text-xs"
                  >
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="font-medium text-[var(--fg)]">
                          {b.emby_series_name || b.emby_name || b.emby_item_id}
                        </span>
                        <Badge variant={b.source === 'manual' ? 'accent' : 'muted'}>
                          {b.source === 'manual' ? '手动绑定' : '自动匹配'}
                        </Badge>
                      </div>
                      <p className="text-[var(--muted)]">
                        {seasonText}
                        {rangeText}
                      </p>
                    </div>
                    <Button
                      size="sm"
                      variant="ghost"
                      className="text-[var(--error)] hover:text-[var(--error)]"
                      disabled={deleteBindingMutation.isPending}
                      onClick={() => deleteBindingMutation.mutate(b.id)}
                    >
                      <Icon name="trash" size={13} />
                    </Button>
                  </li>
                )
              })}
            </ul>
          )}
        </section>
      </div>

      <EmbyBindingModal
        open={bindingModalOpen}
        onClose={() => setBindingModalOpen(false)}
        workId={work.id}
        initialQuery={title}
        existingBindings={bindings}
      />
    </div>
  )
}
