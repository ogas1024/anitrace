import * as React from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, ApiError } from '@/api/client'
import { Icon } from '@/components/Icon'
import { PosterImage } from '@/components/PosterImage'
import { useToast } from '@/components/Toast'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Input, Select } from '@/components/ui/input'
import {
  displayTitle,
  formatEpisodeSort,
  todayDateString,
  type Footprint,
  type FootprintGroup,
} from '@/lib/domain'

const SOURCE_LABELS: Record<string, string> = {
  web: '网页记录',
  emby: 'Emby 同步',
  manual: '手动补记',
}

function FootprintGroupCard({
  group,
  onUpdateDate,
  onDelete,
  busyId,
}: {
  group: FootprintGroup
  onUpdateDate: (id: string, date: string) => void
  onDelete: (id: string) => void
  busyId: string | null
}) {
  const [expanded, setExpanded] = React.useState(false)
  const [editingId, setEditingId] = React.useState<string | null>(null)
  const [draftDate, setDraftDate] = React.useState('')

  const title = displayTitle({ name_cn: group.work_name_cn, name: group.work_name })
  const items = group.items ?? []

  const startEdit = (fp: Footprint) => {
    setEditingId(fp.id)
    setDraftDate(fp.occurred_date)
  }

  return (
    <article className="rounded-2xl border border-[var(--line)] bg-[var(--panel)] p-4">
      <div className="flex items-center gap-4">
        <Link to={`/works/${group.work_id}`} className="w-12 shrink-0 overflow-hidden rounded-lg">
          <PosterImage src={group.work_image_url} title={title} />
        </Link>

        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-medium text-[var(--muted)]">{group.occurred_date}</span>
            {group.work_completed ? <Badge variant="ok">已看完</Badge> : null}
          </div>
          <Link
            to={`/works/${group.work_id}`}
            className="mt-0.5 block truncate text-sm font-semibold text-[var(--fg)] hover:text-[var(--accent)]"
          >
            {title}
          </Link>
          <p className="mt-0.5 text-xs text-[var(--muted)]">{group.summary}</p>
        </div>

        <Button
          size="sm"
          variant="ghost"
          onClick={() => setExpanded((v) => !v)}
          aria-expanded={expanded}
        >
          {expanded ? '收起' : `明细 (${items.length})`}
          <Icon name={expanded ? 'down' : 'chevronRight'} size={14} />
        </Button>
      </div>

      {expanded ? (
        <ul className="mt-3 space-y-2 border-t border-[var(--line)] pt-3">
          {items.map((fp) => {
            const label =
              fp.kind === 'work_completed'
                ? '整部看完'
                : fp.episode_sort != null
                  ? `第 ${formatEpisodeSort(fp.episode_sort)} 集`
                  : '观看单集'
            const isEditing = editingId === fp.id
            const isBusy = busyId === fp.id
            return (
              <li
                key={fp.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-[var(--input)] px-3 py-2 text-xs"
              >
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium text-[var(--fg)]">{label}</span>
                  <Badge variant="muted">{SOURCE_LABELS[fp.source] ?? fp.source}</Badge>
                  <span className="text-[var(--subtle)]">{fp.occurred_date}</span>
                </div>

                {isEditing ? (
                  <form
                    onSubmit={(e) => {
                      e.preventDefault()
                      if (!draftDate) return
                      onUpdateDate(fp.id, draftDate)
                      setEditingId(null)
                    }}
                    className="flex items-center gap-1.5"
                  >
                    <input
                      type="date"
                      value={draftDate}
                      onChange={(e) => setDraftDate(e.target.value)}
                      required
                      aria-label="足迹日期"
                      className="h-8 rounded-md border border-[var(--line-strong)] bg-[var(--panel)] px-2 text-xs text-[var(--fg)]"
                    />
                    <Button type="submit" size="sm" variant="primary" disabled={isBusy}>
                      保存
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => setEditingId(null)}
                      disabled={isBusy}
                    >
                      取消
                    </Button>
                  </form>
                ) : (
                  <div className="flex items-center gap-1">
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={isBusy}
                      onClick={() => startEdit(fp)}
                    >
                      <Icon name="edit" size={13} />
                      改日期
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={isBusy}
                      className="text-[var(--error)] hover:text-[var(--error)]"
                      onClick={() => onDelete(fp.id)}
                    >
                      <Icon name="trash" size={13} />
                      删除
                    </Button>
                  </div>
                )}
              </li>
            )
          })}
        </ul>
      ) : null}
    </article>
  )
}

export function HistoryPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const queryClient = useQueryClient()
  const { notify } = useToast()

  const yearParam = Number.parseInt(searchParams.get('year') ?? '0', 10) || 0
  const monthParam = Number.parseInt(searchParams.get('month') ?? '0', 10) || 0

  const [manualOpen, setManualOpen] = React.useState(false)
  const [workSearch, setWorkSearch] = React.useState('')
  const [selectedWorkId, setSelectedWorkId] = React.useState('')
  const [manualDate, setManualDate] = React.useState(todayDateString)
  const [busyId, setBusyId] = React.useState<string | null>(null)

  const timelineQuery = useQuery({
    queryKey: ['footprints', yearParam, monthParam],
    queryFn: () =>
      api.listFootprints({
        year: yearParam || undefined,
        month: monthParam || undefined,
      }),
  })

  const worksPickerQuery = useQuery({
    queryKey: ['works-picker', workSearch],
    enabled: manualOpen,
    queryFn: () =>
      api.listWorks({
        q: workSearch.trim() || undefined,
        page: 1,
        page_size: 20,
      }),
  })

  const createMutation = useMutation({
    mutationFn: () =>
      api.createFootprint({
        work_id: selectedWorkId,
        occurred_date: manualDate,
      }),
    onSuccess: async () => {
      notify('已补记完成足迹', 'success')
      setManualOpen(false)
      setSelectedWorkId('')
      setWorkSearch('')
      await queryClient.invalidateQueries({ queryKey: ['footprints'] })
    },
    onError: (err) => {
      notify(err instanceof ApiError ? err.message : '补记失败', 'error')
    },
  })

  const updateDateMutation = useMutation({
    mutationFn: ({ id, date }: { id: string; date: string }) => api.updateFootprintDate(id, date),
    onMutate: ({ id }) => setBusyId(id),
    onSuccess: async () => {
      notify('足迹日期已更新', 'success')
      await queryClient.invalidateQueries({ queryKey: ['footprints'] })
    },
    onError: (err) => {
      notify(err instanceof ApiError ? err.message : '更新日期失败', 'error')
    },
    onSettled: () => setBusyId(null),
  })

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api.deleteFootprint(id),
    onMutate: (id) => setBusyId(id),
    onSuccess: async () => {
      notify('已删除该条足迹', 'success')
      await queryClient.invalidateQueries({ queryKey: ['footprints'] })
    },
    onError: (err) => {
      notify(err instanceof ApiError ? err.message : '删除失败', 'error')
    },
    onSettled: () => setBusyId(null),
  })

  const setFilter = (nextYear: number, nextMonth: number) => {
    const next = new URLSearchParams()
    if (nextYear > 0) next.set('year', String(nextYear))
    if (nextYear > 0 && nextMonth > 0) next.set('month', String(nextMonth))
    setSearchParams(next)
  }

  const timeline = timelineQuery.data
  const years = timeline?.available_years ?? []
  const groups = timeline?.groups ?? []
  const summary = timeline?.summary
  const pickerWorks = worksPickerQuery.data?.items ?? []

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-[var(--fg)]">观看足迹</h1>
          <p className="mt-0.5 text-xs text-[var(--muted)]">
            按日期与作品自动折叠聚合，日常标看或 Emby 同步自动记录
          </p>
        </div>
        <Button variant="primary" size="sm" onClick={() => setManualOpen(true)}>
          <Icon name="plus" size={15} />
          手动补记
        </Button>
      </div>

      {/* Annual summary banner */}
      {summary ? (
        <section className="grid grid-cols-3 gap-3 rounded-2xl border border-[var(--line)] bg-[var(--panel)] p-4 sm:p-5">
          <div>
            <p className="text-xs text-[var(--muted)]">{summary.year} 年看完</p>
            <p className="mt-1 text-2xl font-semibold tracking-tight text-[var(--fg)]">
              {summary.works_completed} <span className="text-xs font-normal text-[var(--muted)]">部</span>
            </p>
          </div>
          <div>
            <p className="text-xs text-[var(--muted)]">观看集数</p>
            <p className="mt-1 text-2xl font-semibold tracking-tight text-[var(--fg)]">
              {summary.episodes_watched} <span className="text-xs font-normal text-[var(--muted)]">集</span>
            </p>
          </div>
          <div>
            <p className="text-xs text-[var(--muted)]">活跃天数</p>
            <p className="mt-1 text-2xl font-semibold tracking-tight text-[var(--fg)]">
              {summary.active_days} <span className="text-xs font-normal text-[var(--muted)]">天</span>
            </p>
          </div>
        </section>
      ) : null}

      {/* Year & month filters */}
      <div className="flex flex-wrap items-center gap-2">
        <Button
          size="sm"
          variant={yearParam === 0 ? 'primary' : 'secondary'}
          onClick={() => setFilter(0, 0)}
        >
          全部年份
        </Button>
        {years.map((y) => (
          <Button
            key={y}
            size="sm"
            variant={yearParam === y ? 'primary' : 'secondary'}
            onClick={() => setFilter(y, 0)}
          >
            {y}
          </Button>
        ))}

        {yearParam > 0 ? (
          <div className="ml-auto w-32">
            <Select
              aria-label="按月份筛选"
              value={monthParam}
              onChange={(e) => setFilter(yearParam, Number.parseInt(e.target.value, 10) || 0)}
              className="h-8 text-xs"
            >
              <option value={0}>全年</option>
              {Array.from({ length: 12 }, (_, idx) => idx + 1).map((m) => (
                <option key={m} value={m}>
                  {m} 月
                </option>
              ))}
            </Select>
          </div>
        ) : null}
      </div>

      {/* Folded timeline list */}
      {timelineQuery.isPending ? (
        <div className="space-y-3">
          {Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="h-24 animate-pulse rounded-2xl bg-[var(--panel)]" />
          ))}
        </div>
      ) : timelineQuery.isError ? (
        <div className="rounded-2xl border border-[var(--error)]/30 bg-[var(--error-bg)] p-6 text-sm text-[var(--error)]">
          加载足迹失败：
          {timelineQuery.error instanceof Error ? timelineQuery.error.message : '未知错误'}
        </div>
      ) : groups.length > 0 ? (
        <div className="space-y-3">
          {groups.map((group) => (
            <FootprintGroupCard
              key={`${group.occurred_date}:${group.work_id}`}
              group={group}
              busyId={busyId}
              onUpdateDate={(id, date) => updateDateMutation.mutate({ id, date })}
              onDelete={(id) => deleteMutation.mutate(id)}
            />
          ))}
        </div>
      ) : (
        <div className="rounded-2xl border border-[var(--line)] bg-[var(--panel)] p-10 text-center text-sm text-[var(--muted)]">
          暂无观看足迹。点亮任意单集、标记作品「看过」或点击右上角「手动补记」即可开始记录。
        </div>
      )}

      {/* Manual completion dialog */}
      <Dialog
        open={manualOpen}
        onClose={() => setManualOpen(false)}
        title="手动补记看完记录"
        description="为本地收藏中的作品补录一条某天看完了整部的足迹"
      >
        <form
          onSubmit={(e) => {
            e.preventDefault()
            if (!selectedWorkId || !manualDate) return
            createMutation.mutate()
          }}
          className="space-y-4"
        >
          <div className="space-y-1.5">
            <label htmlFor="manual-work-search" className="block text-xs text-[var(--muted)]">
              搜索本地作品
            </label>
            <Input
              id="manual-work-search"
              value={workSearch}
              onChange={(e) => setWorkSearch(e.target.value)}
              placeholder="输入片名过滤…"
            />
          </div>

          <div className="max-h-52 space-y-1.5 overflow-y-auto rounded-xl border border-[var(--line)] bg-[var(--input)] p-2">
            {worksPickerQuery.isPending ? (
              <p className="p-3 text-xs text-[var(--muted)]">加载作品列表…</p>
            ) : pickerWorks.length > 0 ? (
              pickerWorks.map((w) => {
                const selected = selectedWorkId === w.id
                return (
                  <button
                    key={w.id}
                    type="button"
                    onClick={() => setSelectedWorkId(w.id)}
                    className={`flex w-full items-center justify-between rounded-lg px-3 py-2 text-left text-xs transition-colors cursor-pointer ${
                      selected
                        ? 'bg-[var(--accent)]/20 text-[var(--fg)]'
                        : 'text-[var(--muted)] hover:bg-[var(--surface-hover)] hover:text-[var(--fg)]'
                    }`}
                  >
                    <span className="truncate font-medium">{displayTitle(w)}</span>
                    {selected ? <Icon name="check" size={14} className="text-[var(--accent)]" /> : null}
                  </button>
                )
              })
            ) : (
              <p className="p-3 text-xs text-[var(--muted)]">没有匹配的本地收藏作品</p>
            )}
          </div>

          <div className="space-y-1.5">
            <label htmlFor="manual-date" className="block text-xs text-[var(--muted)]">
              完成日期
            </label>
            <Input
              id="manual-date"
              type="date"
              value={manualDate}
              onChange={(e) => setManualDate(e.target.value)}
              required
            />
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <Button variant="ghost" onClick={() => setManualOpen(false)}>
              取消
            </Button>
            <Button
              type="submit"
              variant="primary"
              disabled={!selectedWorkId || !manualDate || createMutation.isPending}
            >
              {createMutation.isPending ? '保存中…' : '保存补记'}
            </Button>
          </div>
        </form>
      </Dialog>
    </div>
  )
}
