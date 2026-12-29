import * as React from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, ApiError } from '@/api/client'
import { Icon } from '@/components/Icon'
import { useToast } from '@/components/Toast'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import type { EmbyCatalogItem, EmbySeasonPreview, MediaBinding } from '@/lib/domain'

interface PendingBinding {
  emby_item_id: string
  kind: 'movie' | 'season'
  label: string
  episode_start?: number
  episode_end?: number
}

function bindingLabel(b: MediaBinding): string {
  if (b.kind === 'movie') {
    return `电影 · ${b.emby_name || b.emby_item_id}`
  }
  const sNum =
    b.season_number != null
      ? b.season_number === 0
        ? 'Season 00 (Specials)'
        : `Season ${String(b.season_number).padStart(2, '0')}`
      : b.emby_name || b.emby_item_id
  const series = b.emby_series_name ? `${b.emby_series_name} · ` : ''
  const range =
    b.episode_start != null || b.episode_end != null
      ? ` (EP ${b.episode_start ?? 1}–${b.episode_end ?? '末'})`
      : ''
  return `${series}${sNum}${range}`
}

export function EmbyBindingModal(props: {
  open: boolean
  onClose: () => void
  workId: string
  initialQuery: string
  existingBindings: MediaBinding[]
}) {
  if (!props.open) return null
  return <EmbyBindingModalInner {...props} />
}

function EmbyBindingModalInner({
  open,
  onClose,
  workId,
  initialQuery,
  existingBindings,
}: {
  open: boolean
  onClose: () => void
  workId: string
  initialQuery: string
  existingBindings: MediaBinding[]
}) {
  const queryClient = useQueryClient()
  const { notify } = useToast()

  const [search, setSearch] = React.useState(initialQuery)
  const [kindFilter, setKindFilter] = React.useState<'' | 'series' | 'movie'>('')
  const [selectedSeries, setSelectedSeries] = React.useState<EmbyCatalogItem | null>(null)
  const [selectedSeason, setSelectedSeason] = React.useState<EmbySeasonPreview | null>(null)
  const [epStart, setEpStart] = React.useState('')
  const [epEnd, setEpEnd] = React.useState('')
  const [pending, setPending] = React.useState<PendingBinding[]>(() =>
    existingBindings.map((b) => ({
      emby_item_id: b.emby_item_id,
      kind: b.kind === 'movie' ? 'movie' : 'season',
      label: bindingLabel(b),
      episode_start: b.episode_start ?? undefined,
      episode_end: b.episode_end ?? undefined,
    })),
  )

  const catalogQuery = useQuery({
    queryKey: ['emby-catalog', kindFilter, search],
    enabled: open,
    queryFn: () =>
      api.listEmbyCatalogItems({
        kind: kindFilter || undefined,
        q: search.trim() || undefined,
        limit: 50,
      }),
  })

  const seasonsQuery = useQuery({
    queryKey: ['emby-seasons', selectedSeries?.item_id],
    enabled: open && Boolean(selectedSeries),
    queryFn: () => api.listEmbySeriesSeasons(selectedSeries!.item_id),
  })

  const episodesQuery = useQuery({
    queryKey: ['emby-episodes', selectedSeason?.item_id],
    enabled: open && Boolean(selectedSeason),
    queryFn: () => api.listEmbySeasonEpisodes(selectedSeason!.item_id),
  })

  const saveMutation = useMutation({
    mutationFn: () =>
      api.setWorkMediaBindings(
        workId,
        pending.map((item) => ({
          emby_item_id: item.emby_item_id,
          kind: item.kind,
          episode_start: item.episode_start,
          episode_end: item.episode_end,
        })),
      ),
    onSuccess: async () => {
      notify('Emby 手动绑定已保存（自动扫描永不覆盖）', 'success')
      await queryClient.invalidateQueries({ queryKey: ['work-detail', workId] })
      await queryClient.invalidateQueries({ queryKey: ['works'] })
      onClose()
    },
    onError: (err) => {
      notify(err instanceof ApiError ? err.message : '保存 Emby 绑定失败', 'error')
    },
  })

  const addMovie = (item: EmbyCatalogItem) => {
    if (pending.some((p) => p.emby_item_id === item.item_id && p.kind === 'movie')) return
    setPending((prev) => [
      ...prev,
      {
        emby_item_id: item.item_id,
        kind: 'movie',
        label: `电影 · ${item.name}`,
      },
    ])
  }

  const addSelectedSeason = () => {
    if (!selectedSeries || !selectedSeason) return
    const startNum = epStart.trim() ? Number.parseInt(epStart.trim(), 10) : undefined
    const endNum = epEnd.trim() ? Number.parseInt(epEnd.trim(), 10) : undefined
    if (startNum != null && (Number.isNaN(startNum) || startNum < 1)) return
    if (endNum != null && (Number.isNaN(endNum) || endNum < 1)) return

    const seasonTitle =
      selectedSeason.season_number === 0
        ? 'Season 00 (Specials)'
        : selectedSeason.season_number != null
          ? `Season ${String(selectedSeason.season_number).padStart(2, '0')}`
          : selectedSeason.name
    const rangeStr =
      startNum != null || endNum != null ? ` (EP ${startNum ?? 1}–${endNum ?? '末'})` : ''

    setPending((prev) => [
      ...prev.filter((p) => p.emby_item_id !== selectedSeason.item_id),
      {
        emby_item_id: selectedSeason.item_id,
        kind: 'season',
        label: `${selectedSeries.name} · ${seasonTitle}${rangeStr}`,
        episode_start: startNum,
        episode_end: endNum,
      },
    ])
    setEpStart('')
    setEpEnd('')
  }

  const catalogItems = catalogQuery.data?.items ?? []
  const seasonList = seasonsQuery.data?.seasons ?? []
  const episodeList = episodesQuery.data?.episodes ?? []

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="可视化关联 Emby 媒体"
      description="从本地 Emby 快照选择剧集 → 季（含 Season 00 Specials）→ 可选起止集号，保存后自动扫描永不覆盖"
      className="w-[min(760px,calc(100vw-1.5rem))]"
    >
      <div className="space-y-4">
        {/* Pending list */}
        <div className="rounded-xl border border-[var(--line)] bg-[var(--input)] p-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-[var(--muted)]">
              待保存绑定 ({pending.length})
            </span>
            {pending.length > 0 ? (
              <button
                type="button"
                onClick={() => setPending([])}
                className="text-xs text-[var(--error)] hover:underline cursor-pointer"
              >
                清空全部
              </button>
            ) : null}
          </div>
          {pending.length === 0 ? (
            <p className="mt-1.5 text-xs text-[var(--subtle)]">
              当前列表为空（保存空列表将清除此作品的手动绑定）。
            </p>
          ) : (
            <ul className="mt-2 space-y-1.5">
              {pending.map((item, idx) => (
                <li
                  key={`${item.emby_item_id}-${idx}`}
                  className="flex items-center justify-between gap-2 rounded-lg bg-[var(--panel)] px-3 py-1.5 text-xs"
                >
                  <span className="truncate text-[var(--fg)]">{item.label}</span>
                  <button
                    type="button"
                    aria-label="移除该绑定"
                    onClick={() => setPending((prev) => prev.filter((_, i) => i !== idx))}
                    className="text-[var(--muted)] hover:text-[var(--error)] cursor-pointer"
                  >
                    <Icon name="close" size={14} />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>

        {/* Search local Emby catalog */}
        <div className="flex flex-wrap items-center gap-2">
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="搜索已同步的 Emby 剧集或电影名…"
            className="flex-1"
          />
          <div className="flex gap-1">
            {(
              [
                { value: '', label: '全部' },
                { value: 'series', label: '剧集' },
                { value: 'movie', label: '电影' },
              ] as const
            ).map((opt) => (
              <Button
                key={opt.value || 'all'}
                size="sm"
                variant={kindFilter === opt.value ? 'primary' : 'secondary'}
                onClick={() => setKindFilter(opt.value)}
              >
                {opt.label}
              </Button>
            ))}
          </div>
        </div>

        {/* Step 1: Catalog list */}
        <div className="grid gap-4 md:grid-cols-2">
          <div className="space-y-1.5">
            <h3 className="text-xs font-medium text-[var(--muted)]">1. 选择 Emby 电影或剧集</h3>
            <div className="max-h-60 space-y-1 overflow-y-auto rounded-xl border border-[var(--line)] bg-[var(--input)] p-2">
              {catalogQuery.isPending ? (
                <p className="p-3 text-xs text-[var(--muted)]">加载 Emby 快照…</p>
              ) : catalogItems.length > 0 ? (
                catalogItems.map((item) => {
                  const isSeries = item.kind === 'series'
                  const selected = selectedSeries?.item_id === item.item_id
                  return (
                    <div
                      key={item.item_id}
                      className={`flex items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-xs ${
                        selected
                          ? 'bg-[var(--accent)]/20 text-[var(--fg)]'
                          : 'text-[var(--muted)] hover:bg-[var(--surface-hover)] hover:text-[var(--fg)]'
                      }`}
                    >
                      <button
                        type="button"
                        onClick={() => {
                          if (isSeries) {
                            setSelectedSeries(item)
                            setSelectedSeason(null)
                          } else {
                            addMovie(item)
                          }
                        }}
                        className="min-w-0 flex-1 text-left cursor-pointer"
                      >
                        <div className="truncate font-medium text-[var(--fg)]">{item.name}</div>
                        <div className="mt-0.5 flex items-center gap-1.5 text-[11px] text-[var(--subtle)]">
                          <span>{isSeries ? '剧集' : '电影'}</span>
                          {item.year ? <span>· {item.year}</span> : null}
                          {item.tmdb_id ? <span>· TMDB {item.tmdb_id}</span> : null}
                        </div>
                      </button>
                      {!isSeries ? (
                        <Button size="sm" variant="subtle" onClick={() => addMovie(item)}>
                          添加
                        </Button>
                      ) : (
                        <Icon name="chevronRight" size={14} className="shrink-0 opacity-60" />
                      )}
                    </div>
                  )
                })
              ) : (
                <p className="p-3 text-xs text-[var(--muted)]">
                  未找到匹配的 Emby 快照条目。请先在设置中同步 Emby 媒体库。
                </p>
              )}
            </div>
          </div>

          {/* Step 2: Season list (incl. Season 00) */}
          <div className="space-y-1.5">
            <h3 className="text-xs font-medium text-[var(--muted)]">
              2. 选择季（含 Season 00 Specials）
            </h3>
            <div className="max-h-60 space-y-1 overflow-y-auto rounded-xl border border-[var(--line)] bg-[var(--input)] p-2">
              {!selectedSeries ? (
                <p className="p-3 text-xs text-[var(--subtle)]">请在左侧点击一部剧集查看其季列表。</p>
              ) : seasonsQuery.isPending ? (
                <p className="p-3 text-xs text-[var(--muted)]">加载季列表…</p>
              ) : seasonList.length > 0 ? (
                seasonList.map((season) => {
                  const selected = selectedSeason?.item_id === season.item_id
                  const sLabel =
                    season.season_number === 0
                      ? 'Season 00 · Specials'
                      : season.season_number != null
                        ? `Season ${String(season.season_number).padStart(2, '0')} · ${season.name}`
                        : season.name
                  return (
                    <button
                      key={season.item_id}
                      type="button"
                      onClick={() => setSelectedSeason(season)}
                      className={`flex w-full items-center justify-between gap-2 rounded-lg px-3 py-2 text-left text-xs transition-colors cursor-pointer ${
                        selected
                          ? 'bg-[var(--accent)]/20 text-[var(--fg)]'
                          : 'text-[var(--muted)] hover:bg-[var(--surface-hover)] hover:text-[var(--fg)]'
                      }`}
                    >
                      <span className="truncate font-medium">{sLabel}</span>
                      <Badge variant="muted">{season.actual_episode_count} 集</Badge>
                    </button>
                  )
                })
              ) : (
                <p className="p-3 text-xs text-[var(--muted)]">该剧集下暂无已同步的季。</p>
              )}
            </div>
          </div>
        </div>

        {/* Step 3: Episode preview + optional range */}
        {selectedSeason ? (
          <div className="space-y-3 rounded-xl border border-[var(--line)] bg-[var(--input)] p-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-xs font-medium text-[var(--fg)]">
                3. 预览「{selectedSeason.name}」实际集数并可选起止范围
              </h3>
              <div className="flex items-center gap-2">
                <Input
                  type="number"
                  min={1}
                  value={epStart}
                  onChange={(e) => setEpStart(e.target.value)}
                  placeholder="起始集(可选)"
                  aria-label="起始集号"
                  className="h-8 w-28 text-xs"
                />
                <span className="text-xs text-[var(--muted)]">–</span>
                <Input
                  type="number"
                  min={1}
                  value={epEnd}
                  onChange={(e) => setEpEnd(e.target.value)}
                  placeholder="结束集(可选)"
                  aria-label="结束集号"
                  className="h-8 w-28 text-xs"
                />
                <Button size="sm" variant="primary" onClick={addSelectedSeason}>
                  加入待保存
                </Button>
              </div>
            </div>

            {episodesQuery.isPending ? (
              <p className="text-xs text-[var(--muted)]">加载集预览…</p>
            ) : episodeList.length > 0 ? (
              <div className="grid max-h-40 grid-cols-2 gap-1.5 overflow-y-auto sm:grid-cols-3">
                {episodeList.map((ep) => (
                  <div
                    key={ep.item_id}
                    className="flex items-center justify-between gap-1.5 rounded-md bg-[var(--panel)] px-2.5 py-1.5 text-[11px]"
                  >
                    <span className="truncate text-[var(--fg)]">
                      {ep.episode_number != null ? `E${ep.episode_number}` : '#'} {ep.name}
                    </span>
                    {ep.user_played ? (
                      <span className="shrink-0 text-[var(--ok)]">已看</span>
                    ) : null}
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-[var(--muted)]">该季暂无实际集数记录。</p>
            )}
          </div>
        ) : null}

        <div className="flex justify-end gap-2 border-t border-[var(--line)] pt-3">
          <Button variant="ghost" onClick={onClose}>
            取消
          </Button>
          <Button
            variant="primary"
            disabled={saveMutation.isPending}
            onClick={() => saveMutation.mutate()}
          >
            {saveMutation.isPending ? '保存中…' : '保存绑定'}
          </Button>
        </div>
      </div>
    </Dialog>
  )
}
