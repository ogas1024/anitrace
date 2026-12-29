import * as React from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, ApiError } from '@/api/client'
import { Icon } from '@/components/Icon'
import { MediaStatusBadge } from '@/components/MediaStatusBadge'
import { PosterImage } from '@/components/PosterImage'
import { useToast } from '@/components/Toast'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  COLLECTION_STATUS_LABELS,
  COLLECTION_STATUS_ORDER,
  displayTitle,
  extractYear,
  isValidCollectionStatus,
  MEDIA_FILTER_OPTIONS,
  PRIMARY_STATUSES,
  SECONDARY_STATUSES,
  type BangumiSearchItem,
  type CollectionStatus,
  type MediaStatus,
  type Work,
  type WorkListPage,
} from '@/lib/domain'
import { cn } from '@/lib/utils'

const PAGE_SIZE = 24

function StatusSwitcher({
  currentStatus,
  onSelect,
  disabled,
}: {
  currentStatus?: CollectionStatus | null
  onSelect: (next: CollectionStatus) => void
  disabled?: boolean
}) {
  const quickAction = (): { label: string; next: CollectionStatus } | null => {
    if (!currentStatus) return { label: '加入想看', next: 'wish' }
    if (currentStatus === 'wish') return { label: '开始看', next: 'watching' }
    if (currentStatus === 'watching') return { label: '标看过', next: 'completed' }
    return null
  }
  const primary = quickAction()

  return (
    <div className="mt-2.5 flex items-center gap-1.5">
      {primary ? (
        <Button
          size="sm"
          variant={currentStatus === 'watching' ? 'primary' : 'subtle'}
          className="h-8 flex-1 text-xs"
          disabled={disabled}
          onClick={() => onSelect(primary.next)}
        >
          {primary.label}
        </Button>
      ) : null}
      <select
        aria-label="切换收藏状态"
        value={currentStatus ?? ''}
        disabled={disabled}
        onChange={(e) => {
          const val = e.target.value
          if (isValidCollectionStatus(val)) {
            onSelect(val)
          }
        }}
        className={cn(
          'h-8 rounded-md border border-[var(--line)] bg-[var(--input)] px-2 text-xs text-[var(--fg)] focus:border-[var(--accent)]/50 focus:outline-none',
          primary ? 'w-20 shrink-0' : 'w-full',
        )}
      >
        {!currentStatus ? (
          <option value="" disabled>
            收藏…
          </option>
        ) : null}
        {COLLECTION_STATUS_ORDER.map((st) => (
          <option key={st} value={st}>
            {COLLECTION_STATUS_LABELS[st]}
          </option>
        ))}
      </select>
    </div>
  )
}

function WorkCard({
  work,
  showRating,
  onChangeStatus,
}: {
  work: Work
  showRating: boolean
  onChangeStatus: (work: Work, next: CollectionStatus) => void
}) {
  const title = displayTitle(work)
  const year = extractYear(work.air_date)
  const currentStatus = isValidCollectionStatus(work.status) ? work.status : null
  const progress =
    work.total_episodes > 0
      ? `${work.watched_episodes}/${work.total_episodes}`
      : work.watched_episodes > 0
        ? `${work.watched_episodes} 集`
        : null

  return (
    <article className="poster-card-surface flex flex-col overflow-hidden rounded-xl border border-[var(--line)] bg-[var(--panel)]">
      <Link to={`/works/${work.id}`} className="group relative block overflow-hidden">
        <PosterImage src={work.image_url} title={title} />
        {work.media_status && work.media_status !== 'unknown' ? (
          <div className="absolute top-2 left-2">
            <MediaStatusBadge status={work.media_status} />
          </div>
        ) : null}
        {progress ? (
          <div className="absolute right-2 bottom-2 rounded-md bg-black/72 px-1.5 py-0.5 text-[11px] font-medium text-white backdrop-blur-xs">
            {progress}
          </div>
        ) : null}
      </Link>

      <div className="flex flex-1 flex-col p-2.5">
        <Link
          to={`/works/${work.id}`}
          title={title}
          className="line-clamp-2 min-h-[2.6em] text-[13px] font-medium leading-snug text-[var(--fg)] hover:text-[var(--accent)]"
        >
          {title}
        </Link>

        <div className="mt-1 flex items-center justify-between gap-2 text-[11px] text-[var(--muted)]">
          <span>{year || '年代未知'}</span>
          {showRating && work.score && work.score > 0 ? (
            <span className="inline-flex items-center gap-0.5 text-[var(--accent)]">
              <Icon name="star" size={11} />
              {work.score.toFixed(1)}
            </span>
          ) : null}
        </div>

        <div className="mt-auto">
          <StatusSwitcher
            currentStatus={currentStatus}
            onSelect={(next) => onChangeStatus(work, next)}
          />
        </div>
      </div>
    </article>
  )
}

export function LibraryPage({ mode = 'library' }: { mode?: 'library' | 'search' }) {
  const { status: statusParam } = useParams<{ status?: string }>()
  const [searchParams, setSearchParams] = useSearchParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { notify } = useToast()

  const activeStatus: CollectionStatus = isValidCollectionStatus(statusParam)
    ? statusParam
    : 'watching'
  const mediaFilter = (searchParams.get('media') ?? '') as '' | MediaStatus
  const queryText = (searchParams.get('q') ?? '').trim()
  const page = Math.max(1, Number.parseInt(searchParams.get('page') ?? '1', 10) || 1)
  const [draftState, setDraftState] = React.useState<{ base: string; value: string } | null>(null)
  const searchDraft = draftState && draftState.base === queryText ? draftState.value : queryText
  const setSearchDraft = (value: string) => setDraftState({ base: queryText, value })

  const settingsQuery = useQuery({
    queryKey: ['settings'],
    queryFn: api.getSettings,
    staleTime: 60_000,
  })
  const showRating = Boolean(settingsQuery.data?.show_bangumi_rating)

  const worksQueryKey = ['works', activeStatus, mediaFilter, queryText, page] as const

  const worksQuery = useQuery({
    queryKey: worksQueryKey,
    enabled: mode === 'library',
    queryFn: () =>
      api.listWorks({
        status: activeStatus,
        media_status: mediaFilter || undefined,
        q: queryText || undefined,
        page,
        page_size: PAGE_SIZE,
      }),
  })

  const shouldShowRecommendations =
    mode === 'library' &&
    activeStatus === 'watching' &&
    !mediaFilter &&
    !queryText &&
    page === 1 &&
    worksQuery.isSuccess &&
    worksQuery.data.total === 0

  const recommendationsQuery = useQuery({
    queryKey: ['wish-recommendations'],
    enabled: shouldShowRecommendations,
    queryFn: () => api.recommendWishWorks(3),
    staleTime: Number.POSITIVE_INFINITY,
  })

  const bangumiSearchQueryKey = ['bangumi-search', queryText, page] as const
  const bangumiSearchQuery = useQuery({
    queryKey: bangumiSearchQueryKey,
    enabled: mode === 'search' && queryText.length > 0,
    queryFn: () => api.searchBangumi(queryText, page),
  })

  // 0ms optimistic collection status mutation for local works.
  const statusMutation = useMutation({
    mutationFn: ({ work, next }: { work: Work; next: CollectionStatus }) =>
      api.setWorkStatus(work.id, next),
    onMutate: async ({ work, next }) => {
      await queryClient.cancelQueries({ queryKey: ['works'] })
      const prevPage = queryClient.getQueryData<WorkListPage>(worksQueryKey)
      const prevRecs = queryClient.getQueryData<{ items: Work[] }>(['wish-recommendations'])

      if (prevPage) {
        const prevItems = prevPage.items ?? []
        const nextItems =
          next === activeStatus
            ? prevItems.map((w) => (w.id === work.id ? { ...w, status: next } : w))
            : prevItems.filter((w) => w.id !== work.id)
        const nextTotal =
          next === activeStatus ? prevPage.total : Math.max(0, prevPage.total - 1)
        queryClient.setQueryData<WorkListPage>(worksQueryKey, {
          ...prevPage,
          items: nextItems,
          total: nextTotal,
        })
      }

      if (prevRecs && next !== 'wish') {
        queryClient.setQueryData<{ items: Work[] | null }>(['wish-recommendations'], {
          items: (prevRecs.items ?? []).filter((w) => w.id !== work.id),
        })
      }

      notify(`已将《${displayTitle(work)}》设为${COLLECTION_STATUS_LABELS[next]}`, 'success')
      return { prevPage, prevRecs }
    },
    onError: (err, _vars, ctx) => {
      if (ctx?.prevPage) {
        queryClient.setQueryData(worksQueryKey, ctx.prevPage)
      }
      if (ctx?.prevRecs) {
        queryClient.setQueryData(['wish-recommendations'], ctx.prevRecs)
      }
      notify(err instanceof ApiError ? err.message : '更新状态失败，已回滚', 'error')
    },
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: ['works'] })
      void queryClient.invalidateQueries({ queryKey: ['footprints'] })
      void queryClient.invalidateQueries({ queryKey: ['wish-recommendations'] })
    },
  })

  // 0ms optimistic add/update from Bangumi search results.
  const searchStatusMutation = useMutation({
    mutationFn: ({ item, next }: { item: BangumiSearchItem; next: CollectionStatus }) =>
      api.setWorkStatusBySubject(item.bangumi_subject_id, {
        status: next,
        name: item.name,
        name_cn: item.name_cn,
        image_url: item.image_url,
        summary: item.summary,
        air_date: item.air_date,
        total_episodes: item.total_episodes,
        score: item.score,
        rank: item.rank,
      }),
    onMutate: async ({ item, next }) => {
      await queryClient.cancelQueries({ queryKey: bangumiSearchQueryKey })
      const prev = queryClient.getQueryData(bangumiSearchQueryKey)
      queryClient.setQueryData(bangumiSearchQueryKey, (old: typeof bangumiSearchQuery.data) => {
        if (!old) return old
        return {
          ...old,
          items: (old.items ?? []).map((row) =>
            row.bangumi_subject_id === item.bangumi_subject_id
              ? { ...row, local_status: next }
              : row,
          ),
        }
      })
      notify(`已将《${displayTitle(item)}》加入${COLLECTION_STATUS_LABELS[next]}`, 'success')
      return { prev }
    },
    onSuccess: (savedWork, { item }) => {
      queryClient.setQueryData(bangumiSearchQueryKey, (old: typeof bangumiSearchQuery.data) => {
        if (!old) return old
        return {
          ...old,
          items: (old.items ?? []).map((row) =>
            row.bangumi_subject_id === item.bangumi_subject_id
              ? { ...row, local_work_id: savedWork.id, local_status: savedWork.status }
              : row,
          ),
        }
      })
    },
    onError: (err, _vars, ctx) => {
      if (ctx?.prev) {
        queryClient.setQueryData(bangumiSearchQueryKey, ctx.prev)
      }
      notify(err instanceof ApiError ? err.message : '保存收藏失败，已回滚', 'error')
    },
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: ['works'] })
      void queryClient.invalidateQueries({ queryKey: ['footprints'] })
    },
  })

  const updateParam = (key: string, value: string) => {
    const next = new URLSearchParams(searchParams)
    if (value) {
      next.set(key, value)
    } else {
      next.delete(key)
    }
    if (key !== 'page') {
      next.delete('page')
    }
    setSearchParams(next)
  }

  if (mode === 'search') {
    const searchResult = bangumiSearchQuery.data
    const searchItems = searchResult?.items ?? []
    const totalPages = searchResult
      ? Math.max(1, Math.ceil(searchResult.total / (searchResult.page_size || 20)))
      : 1

    return (
      <div className="space-y-6">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h1 className="text-xl font-semibold text-[var(--fg)]">Bangumi 全站搜索</h1>
            <p className="mt-0.5 text-xs text-[var(--muted)]">
              每次翻页单次直查 Bangumi 动画条目（20 条/页），不阻塞本地写库
            </p>
          </div>
          <Button variant="ghost" size="sm" onClick={() => navigate('/library/watching')}>
            <Icon name="back" size={15} />
            返回收藏墙
          </Button>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault()
            const q = searchDraft.trim()
            if (!q) return
            setSearchParams({ q })
          }}
          className="flex max-w-xl items-center gap-2"
        >
          <input
            type="search"
            value={searchDraft}
            onChange={(e) => setSearchDraft(e.target.value)}
            placeholder="输入完整中文或日文动画名…"
            className="h-10 flex-1 rounded-xl border border-[var(--line)] bg-[var(--panel)] px-4 text-sm text-[var(--fg)] placeholder:text-[var(--subtle)] focus:border-[var(--accent)]/50 focus:outline-none"
          />
          <Button type="submit" variant="primary">
            <Icon name="search" size={15} />
            搜索
          </Button>
        </form>

        {!queryText ? (
          <div className="rounded-2xl border border-[var(--line)] bg-[var(--panel)] p-10 text-center text-sm text-[var(--muted)]">
            输入动画名称并回车，搜索 Bangumi 全站动画条目。
          </div>
        ) : bangumiSearchQuery.isPending ? (
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6">
            {Array.from({ length: 12 }).map((_, i) => (
              <div
                key={i}
                className="aspect-[2/3] animate-pulse rounded-xl bg-[var(--panel)]"
              />
            ))}
          </div>
        ) : bangumiSearchQuery.isError ? (
          <div className="rounded-2xl border border-[var(--error)]/30 bg-[var(--error-bg)] p-6 text-sm text-[var(--error)]">
            搜索失败：
            {bangumiSearchQuery.error instanceof Error
              ? bangumiSearchQuery.error.message
              : '请检查 Bangumi 网络或出站代理配置'}
          </div>
        ) : searchResult && searchItems.length === 0 ? (
          <div className="rounded-2xl border border-[var(--line)] bg-[var(--panel)] p-10 text-center text-sm text-[var(--muted)]">
            没有找到与「{queryText}」相关的 Bangumi 动画条目。
          </div>
        ) : searchResult ? (
          <>
            <p className="text-xs text-[var(--muted)]">
              共 {searchResult.total} 条结果 · 第 {searchResult.page} / {totalPages} 页
            </p>
            <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6">
              {searchItems.map((item) => {
                const title = displayTitle(item)
                const localStatus = isValidCollectionStatus(item.local_status)
                  ? item.local_status
                  : null
                const year = extractYear(item.air_date)
                return (
                  <article
                    key={item.bangumi_subject_id}
                    className="poster-card-surface flex flex-col overflow-hidden rounded-xl border border-[var(--line)] bg-[var(--panel)]"
                  >
                    {item.local_work_id ? (
                      <Link to={`/works/${item.local_work_id}`} className="relative block">
                        <PosterImage src={item.image_url} title={title} />
                      </Link>
                    ) : (
                      <a
                        href={`https://bgm.tv/subject/${item.bangumi_subject_id}`}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="relative block"
                      >
                        <PosterImage src={item.image_url} title={title} />
                      </a>
                    )}
                    <div className="flex flex-1 flex-col p-2.5">
                      <div
                        title={title}
                        className="line-clamp-2 min-h-[2.6em] text-[13px] font-medium leading-snug text-[var(--fg)]"
                      >
                        {item.local_work_id ? (
                          <Link
                            to={`/works/${item.local_work_id}`}
                            className="hover:text-[var(--accent)]"
                          >
                            {title}
                          </Link>
                        ) : (
                          title
                        )}
                      </div>
                      <div className="mt-1 flex items-center justify-between text-[11px] text-[var(--muted)]">
                        <span>{year || '年代未知'}</span>
                        {showRating && item.score && item.score > 0 ? (
                          <span className="inline-flex items-center gap-0.5 text-[var(--accent)]">
                            <Icon name="star" size={11} />
                            {item.score.toFixed(1)}
                          </span>
                        ) : null}
                      </div>
                      <div className="mt-auto">
                        <StatusSwitcher
                          currentStatus={localStatus}
                          onSelect={(next) => searchStatusMutation.mutate({ item, next })}
                        />
                      </div>
                    </div>
                  </article>
                )
              })}
            </div>

            {totalPages > 1 ? (
              <div className="flex items-center justify-center gap-3 pt-2">
                <Button
                  size="sm"
                  disabled={page <= 1}
                  onClick={() => updateParam('page', String(page - 1))}
                >
                  上一页
                </Button>
                <span className="text-xs text-[var(--muted)]">
                  第 {page} / {totalPages} 页
                </span>
                <Button
                  size="sm"
                  disabled={page >= totalPages}
                  onClick={() => updateParam('page', String(page + 1))}
                >
                  下一页
                </Button>
              </div>
            ) : null}
          </>
        ) : null}
      </div>
    )
  }

  // Library collection wall mode
  const data = worksQuery.data
  const libraryItems = data?.items ?? []
  const recItems = recommendationsQuery.data?.items ?? []
  const totalPages = data ? Math.max(1, Math.ceil(data.total / (data.page_size || PAGE_SIZE))) : 1

  return (
    <div className="space-y-5">
      {/* Status & Emby media filter toolbar */}
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <div className="flex flex-wrap items-center gap-1.5">
          {PRIMARY_STATUSES.map((st) => (
            <Link
              key={st}
              to={`/library/${st}${mediaFilter ? `?media=${mediaFilter}` : ''}`}
              className={cn(
                'rounded-full px-3.5 py-1.5 text-sm font-medium transition-colors',
                activeStatus === st
                  ? 'bg-[var(--primary)] text-[var(--primary-ink)]'
                  : 'bg-[var(--panel)] text-[var(--muted)] border border-[var(--line)] hover:text-[var(--fg)]',
              )}
            >
              {COLLECTION_STATUS_LABELS[st]}
            </Link>
          ))}

          <span className="mx-1 h-4 w-px bg-[var(--line)]" aria-hidden="true" />

          {SECONDARY_STATUSES.map((st) => (
            <Link
              key={st}
              to={`/library/${st}${mediaFilter ? `?media=${mediaFilter}` : ''}`}
              className={cn(
                'rounded-full px-3 py-1.5 text-xs font-medium transition-colors',
                activeStatus === st
                  ? 'bg-[var(--surface-raised)] text-[var(--fg)] border border-[var(--line-strong)]'
                  : 'text-[var(--muted)] hover:bg-[var(--panel)] hover:text-[var(--fg)]',
              )}
            >
              {COLLECTION_STATUS_LABELS[st]}
            </Link>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Emby 入库筛选">
          {MEDIA_FILTER_OPTIONS.map((opt) => (
            <button
              key={opt.value || 'all'}
              type="button"
              onClick={() => updateParam('media', opt.value)}
              className={cn(
                'rounded-full px-3 py-1 text-xs font-medium transition-colors cursor-pointer',
                mediaFilter === opt.value
                  ? 'bg-[var(--accent)]/18 text-[var(--accent)] border border-[var(--accent)]/35'
                  : 'border border-[var(--line)] bg-[var(--panel)] text-[var(--muted)] hover:text-[var(--fg)]',
              )}
            >
              {opt.label}
            </button>
          ))}
        </div>
      </div>

      {/* Active local query hint + quick jump to Bangumi remote search */}
      {queryText ? (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--line)] bg-[var(--panel)] px-4 py-2.5 text-xs">
          <span className="text-[var(--muted)]">
            正在本地筛选「<strong className="text-[var(--fg)]">{queryText}</strong>」
            {data ? ` · 共 ${data.total} 部` : ''}
          </span>
          <div className="flex items-center gap-2">
            <Button
              size="sm"
              variant="subtle"
              onClick={() => navigate(`/search?q=${encodeURIComponent(queryText)}`)}
            >
              <Icon name="search" size={13} />
              去 Bangumi 全站搜「{queryText}」
            </Button>
            <Button size="sm" variant="ghost" onClick={() => updateParam('q', '')}>
              清除
            </Button>
          </div>
        </div>
      ) : null}

      {/* Loading skeleton */}
      {worksQuery.isPending ? (
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6">
          {Array.from({ length: 12 }).map((_, i) => (
            <div
              key={i}
              className="aspect-[2/3] animate-pulse rounded-xl bg-[var(--panel)]"
            />
          ))}
        </div>
      ) : worksQuery.isError ? (
        <div className="rounded-2xl border border-[var(--error)]/30 bg-[var(--error-bg)] p-6 text-sm text-[var(--error)]">
          加载收藏失败：
          {worksQuery.error instanceof Error ? worksQuery.error.message : '未知错误'}
        </div>
      ) : data && libraryItems.length > 0 ? (
        <>
          <div className="flex items-center justify-between text-xs text-[var(--muted)]">
            <span>
              {COLLECTION_STATUS_LABELS[activeStatus]} · 共 {data.total} 部
            </span>
            {mediaFilter ? <Badge variant="accent">已筛选：{MEDIA_FILTER_OPTIONS.find((x) => x.value === mediaFilter)?.label}</Badge> : null}
          </div>

          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6">
            {libraryItems.map((work) => (
              <WorkCard
                key={work.id}
                work={work}
                showRating={showRating}
                onChangeStatus={(w, next) => statusMutation.mutate({ work: w, next })}
              />
            ))}
          </div>

          {totalPages > 1 ? (
            <div className="flex items-center justify-center gap-3 pt-2">
              <Button
                size="sm"
                disabled={page <= 1}
                onClick={() => updateParam('page', String(page - 1))}
              >
                上一页
              </Button>
              <span className="text-xs text-[var(--muted)]">
                第 {page} / {totalPages} 页
              </span>
              <Button
                size="sm"
                disabled={page >= totalPages}
                onClick={() => updateParam('page', String(page + 1))}
              >
                下一页
              </Button>
            </div>
          ) : null}
        </>
      ) : shouldShowRecommendations ? (
        <section className="space-y-5 rounded-2xl border border-[var(--line)] bg-[var(--panel)] p-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-base font-semibold text-[var(--fg)]">当前没有正在看的番</h2>
              <p className="mt-0.5 text-xs text-[var(--muted)]">
                从你的「想看」里随机挑了最多 3 部，随时开坑
              </p>
            </div>
            <Button
              size="sm"
              variant="secondary"
              disabled={recommendationsQuery.isFetching}
              onClick={() => void recommendationsQuery.refetch()}
            >
              <Icon name="shuffle" size={14} />
              换一批
            </Button>
          </div>

          {recItems.length > 0 ? (
            <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
              {recItems.map((work) => (
                <WorkCard
                  key={work.id}
                  work={work}
                  showRating={showRating}
                  onChangeStatus={(w, next) => statusMutation.mutate({ work: w, next })}
                />
              ))}
            </div>
          ) : (
            <div className="rounded-xl border border-dashed border-[var(--line)] p-6 text-center text-sm text-[var(--muted)]">
              「想看」列表也还是空的。可以先去{' '}
              <Link to="/settings" className="text-[var(--accent)] underline underline-offset-2">
                设置
              </Link>{' '}
              同步 Bangumi 收藏，或在顶栏搜索添加新番。
            </div>
          )}
        </section>
      ) : (
        <div className="rounded-2xl border border-[var(--line)] bg-[var(--panel)] p-10 text-center">
          <p className="text-sm text-[var(--muted)]">
            {queryText || mediaFilter
              ? '当前筛选条件下没有匹配的作品。'
              : `「${COLLECTION_STATUS_LABELS[activeStatus]}」暂时为空。`}
          </p>
          <div className="mt-4 flex justify-center gap-2">
            {mediaFilter ? (
              <Button size="sm" onClick={() => updateParam('media', '')}>
                清除入库筛选
              </Button>
            ) : null}
            {queryText ? (
              <Button
                size="sm"
                variant="primary"
                onClick={() => navigate(`/search?q=${encodeURIComponent(queryText)}`)}
              >
                去 Bangumi 全站搜「{queryText}」
              </Button>
            ) : null}
          </div>
        </div>
      )}
    </div>
  )
}
