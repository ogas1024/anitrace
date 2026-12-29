import * as React from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { api, ApiError } from '@/api/client'
import { Icon } from '@/components/Icon'
import { useToast } from '@/components/Toast'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input, Select, Textarea } from '@/components/ui/input'
import {
  buildResourceSearchLinks,
  emptyResourceTags,
  RESOURCE_AUDIO_CODECS,
  RESOURCE_BIT_DEPTHS,
  RESOURCE_RESOLUTIONS,
  RESOURCE_SOURCES,
  RESOURCE_SUBTITLE_LANGUAGES,
  RESOURCE_SUBTITLE_TYPES,
  RESOURCE_VIDEO_CODECS,
  SUBTITLE_LANGUAGE_LABEL_MAP,
  SUBTITLE_TYPE_LABEL_MAP,
  type ResourceNote,
  type ResourceTags,
} from '@/lib/domain'
import { cn } from '@/lib/utils'

function toggleValue(list: string[], value: string): string[] {
  return list.includes(value) ? list.filter((x) => x !== value) : [...list, value]
}

export function ResourceEditorSection({
  workId,
  searchQuery,
  resource,
}: {
  workId: string
  searchQuery: string
  resource: ResourceNote
}) {
  const queryClient = useQueryClient()
  const { notify } = useToast()

  const [editing, setEditing] = React.useState(false)
  const [sourceURL, setSourceURL] = React.useState(resource.source_url ?? '')
  const [sourceTitle, setSourceTitle] = React.useState(resource.source_title ?? '')
  const [note, setNote] = React.useState(resource.note ?? '')
  const [tags, setTags] = React.useState<ResourceTags>(resource.tags ?? emptyResourceTags())
  const [groupsInput, setGroupsInput] = React.useState(
    (resource.tags?.release_groups ?? []).join(', '),
  )
  const [warnings, setWarnings] = React.useState<string[]>([])

  const startEditing = () => {
    setSourceURL(resource.source_url ?? '')
    setSourceTitle(resource.source_title ?? '')
    setNote(resource.note ?? '')
    setTags(resource.tags ?? emptyResourceTags())
    setGroupsInput((resource.tags?.release_groups ?? []).join(', '))
    setWarnings([])
    setEditing(true)
  }

  const inspectMutation = useMutation({
    mutationFn: (mode: 'url' | 'title') => {
      if (mode === 'url') {
        return api.inspectResource({ source_url: sourceURL.trim() })
      }
      return api.inspectResource({ title: sourceTitle.trim() })
    },
    onSuccess: (res) => {
      setSourceTitle(res.source_title)
      setTags(res.tags)
      setGroupsInput((res.tags.release_groups ?? []).join(', '))
      setWarnings(res.warnings ?? [])
      notify('已解析 8 项标签建议，请确认后保存', 'success')
    },
    onError: (err) => {
      notify(err instanceof ApiError ? err.message : '抓取或解析失败，可改为粘贴纯文本标题', 'error')
    },
  })

  const saveMutation = useMutation({
    mutationFn: () => {
      const releaseGroups = groupsInput
        .split(/[,，/]+/)
        .map((s) => s.trim())
        .filter(Boolean)
      const trimmedURL = sourceURL.trim()
      const trimmedTitle = sourceTitle.trim()
      return api.replaceWorkResource(workId, {
        source_url: trimmedURL || null,
        source_title: trimmedTitle || null,
        note,
        tags: {
          release_groups: releaseGroups,
          resolution: tags.resolution ?? null,
          source: tags.source ?? null,
          video_codec: tags.video_codec ?? null,
          video_bit_depth: tags.video_bit_depth ?? null,
          audio_codecs: tags.audio_codecs ?? [],
          subtitle_languages: tags.subtitle_languages ?? [],
          subtitle_types: tags.subtitle_types ?? [],
        },
      })
    },
    onSuccess: async () => {
      notify('当前资源已保存', 'success')
      setEditing(false)
      setWarnings([])
      await queryClient.invalidateQueries({ queryKey: ['work-detail', workId] })
    },
    onError: (err) => {
      notify(err instanceof ApiError ? err.message : '保存资源失败', 'error')
    },
  })

  const searchLinks = buildResourceSearchLinks(searchQuery)
  const savedTags = resource.tags ?? emptyResourceTags()
  const hasSavedContent = Boolean(
    resource.source_url ||
      resource.source_title ||
      resource.note ||
      savedTags.release_groups.length ||
      savedTags.resolution ||
      savedTags.source ||
      savedTags.video_codec ||
      savedTags.video_bit_depth ||
      savedTags.audio_codecs.length ||
      savedTags.subtitle_languages.length ||
      savedTags.subtitle_types.length,
  )

  return (
    <section className="rounded-2xl border border-[var(--line)] bg-[var(--panel)] p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Icon name="archive" size={17} className="text-[var(--muted)]" />
          <h2 className="text-base font-semibold text-[var(--fg)]">当前资源</h2>
        </div>
        <Button
          size="sm"
          variant="ghost"
          onClick={() => (editing ? setEditing(false) : startEditing())}
        >
          <Icon name={editing ? 'close' : 'edit'} size={14} />
          {editing ? '收起编辑' : '编辑资源'}
        </Button>
      </div>

      {/* Quick search links (dmhy / Mikan / Nyaa) */}
      <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-[var(--muted)]">
        <span>快捷搜片：</span>
        {searchLinks.map((item) => (
          <a
            key={item.name}
            href={item.url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 rounded-full border border-[var(--line)] bg-[var(--input)] px-2.5 py-1 text-[var(--muted)] transition-colors hover:border-[var(--line-strong)] hover:text-[var(--fg)]"
          >
            <span>{item.name}</span>
            <Icon name="external" size={11} />
          </a>
        ))}
      </div>

      {/* Summary view */}
      {!editing ? (
        <div className="mt-4 space-y-3">
          {!hasSavedContent ? (
            <p className="text-xs text-[var(--muted)]">
              尚未记录资源来源。点击右上角「编辑资源」，粘贴 dmhy / Mikan / Nyaa 链接即可自动解析 8 项标签。
            </p>
          ) : (
            <>
              {resource.source_url ? (
                <a
                  href={resource.source_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex max-w-full items-center gap-1.5 text-xs text-[var(--accent)] hover:underline"
                >
                  <Icon name="link" size={13} className="shrink-0" />
                  <span className="truncate">{resource.source_title || resource.source_url}</span>
                  <Icon name="external" size={12} className="shrink-0" />
                </a>
              ) : resource.source_title ? (
                <p className="break-all text-xs font-medium text-[var(--fg)]">
                  {resource.source_title}
                </p>
              ) : null}

              <div className="flex flex-wrap gap-1.5">
                {savedTags.release_groups.map((g) => (
                  <Badge key={`g-${g}`} variant="accent">
                    {g}
                  </Badge>
                ))}
                {savedTags.resolution ? <Badge>{savedTags.resolution}</Badge> : null}
                {savedTags.source ? <Badge>{savedTags.source}</Badge> : null}
                {savedTags.video_codec ? <Badge>{savedTags.video_codec}</Badge> : null}
                {savedTags.video_bit_depth ? <Badge>{savedTags.video_bit_depth}bit</Badge> : null}
                {savedTags.audio_codecs.map((a) => (
                  <Badge key={`a-${a}`} variant="muted">
                    {a}
                  </Badge>
                ))}
                {savedTags.subtitle_languages.map((lang) => (
                  <Badge key={`sl-${lang}`} variant="ok">
                    {SUBTITLE_LANGUAGE_LABEL_MAP[lang] ?? lang}
                  </Badge>
                ))}
                {savedTags.subtitle_types.map((st) => (
                  <Badge key={`st-${st}`} variant="muted">
                    {SUBTITLE_TYPE_LABEL_MAP[st] ?? st}
                  </Badge>
                ))}
              </div>

              {resource.note ? (
                <p className="whitespace-pre-line rounded-xl bg-[var(--input)] p-3 text-xs text-[var(--muted)]">
                  {resource.note}
                </p>
              ) : null}
            </>
          )}
        </div>
      ) : (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            saveMutation.mutate()
          }}
          className="mt-4 space-y-4 border-t border-[var(--line)] pt-4"
        >
          <div className="space-y-1.5">
            <label htmlFor="res-url" className="block text-xs text-[var(--muted)]">
              来源链接（dmhy / Mikan / Nyaa）
            </label>
            <div className="flex gap-2">
              <Input
                id="res-url"
                value={sourceURL}
                onChange={(e) => setSourceURL(e.target.value)}
                placeholder="https://mikanani.me/Home/Episode/..."
              />
              <Button
                variant="subtle"
                disabled={!sourceURL.trim() || inspectMutation.isPending}
                onClick={() => inspectMutation.mutate('url')}
              >
                {inspectMutation.isPending ? '抓取中…' : '抓取解析'}
              </Button>
            </div>
          </div>

          <div className="space-y-1.5">
            <label htmlFor="res-title" className="block text-xs text-[var(--muted)]">
              原始发布标题（抓取出错时可直接粘贴纯文本解析）
            </label>
            <div className="flex gap-2">
              <Input
                id="res-title"
                value={sourceTitle}
                onChange={(e) => setSourceTitle(e.target.value)}
                placeholder="[ANi] 作品名 - 01 [1080P][Baha][WEB-DL][AAC AVC][CHT]"
              />
              <Button
                variant="subtle"
                disabled={!sourceTitle.trim() || inspectMutation.isPending}
                onClick={() => inspectMutation.mutate('title')}
              >
                解析标题
              </Button>
            </div>
          </div>

          {warnings.length > 0 ? (
            <div className="rounded-xl bg-[var(--warn-bg)] px-3.5 py-2.5 text-xs text-[var(--warn)]">
              <p className="font-medium">解析提示：</p>
              <ul className="mt-1 list-disc pl-4">
                {warnings.map((w, i) => (
                  <li key={i}>{w}</li>
                ))}
              </ul>
            </div>
          ) : null}

          {/* 8 structured tags */}
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1 sm:col-span-2">
              <label htmlFor="res-groups" className="block text-xs text-[var(--muted)]">
                发布组（多个用逗号分隔，最多 8 个）
              </label>
              <Input
                id="res-groups"
                value={groupsInput}
                onChange={(e) => setGroupsInput(e.target.value)}
                placeholder="例如：VCB-Studio, 漫猫字幕组"
              />
            </div>

            <div className="space-y-1">
              <label htmlFor="res-resolution" className="block text-xs text-[var(--muted)]">
                分辨率
              </label>
              <Select
                id="res-resolution"
                value={tags.resolution ?? ''}
                onChange={(e) =>
                  setTags((prev) => ({ ...prev, resolution: e.target.value || null }))
                }
              >
                <option value="">未指定</option>
                {RESOURCE_RESOLUTIONS.map((v) => (
                  <option key={v} value={v}>
                    {v}
                  </option>
                ))}
              </Select>
            </div>

            <div className="space-y-1">
              <label htmlFor="res-source" className="block text-xs text-[var(--muted)]">
                片源
              </label>
              <Select
                id="res-source"
                value={tags.source ?? ''}
                onChange={(e) => setTags((prev) => ({ ...prev, source: e.target.value || null }))}
              >
                <option value="">未指定</option>
                {RESOURCE_SOURCES.map((v) => (
                  <option key={v} value={v}>
                    {v}
                  </option>
                ))}
              </Select>
            </div>

            <div className="space-y-1">
              <label htmlFor="res-vcodec" className="block text-xs text-[var(--muted)]">
                视频编码
              </label>
              <Select
                id="res-vcodec"
                value={tags.video_codec ?? ''}
                onChange={(e) =>
                  setTags((prev) => ({ ...prev, video_codec: e.target.value || null }))
                }
              >
                <option value="">未指定</option>
                {RESOURCE_VIDEO_CODECS.map((v) => (
                  <option key={v} value={v}>
                    {v}
                  </option>
                ))}
              </Select>
            </div>

            <div className="space-y-1">
              <label htmlFor="res-bitdepth" className="block text-xs text-[var(--muted)]">
                位深
              </label>
              <Select
                id="res-bitdepth"
                value={tags.video_bit_depth ?? ''}
                onChange={(e) =>
                  setTags((prev) => ({
                    ...prev,
                    video_bit_depth: e.target.value ? Number.parseInt(e.target.value, 10) : null,
                  }))
                }
              >
                <option value="">未指定</option>
                {RESOURCE_BIT_DEPTHS.map((v) => (
                  <option key={v} value={v}>
                    {v}-bit
                  </option>
                ))}
              </Select>
            </div>
          </div>

          <div className="space-y-2">
            <span className="block text-xs text-[var(--muted)]">音频编码</span>
            <div className="flex flex-wrap gap-1.5">
              {RESOURCE_AUDIO_CODECS.map((codec) => {
                const active = tags.audio_codecs.includes(codec)
                return (
                  <button
                    key={codec}
                    type="button"
                    onClick={() =>
                      setTags((prev) => ({
                        ...prev,
                        audio_codecs: toggleValue(prev.audio_codecs, codec),
                      }))
                    }
                    className={cn(
                      'rounded-full px-2.5 py-1 text-xs transition-colors cursor-pointer',
                      active
                        ? 'bg-[var(--accent)]/20 text-[var(--accent)] border border-[var(--accent)]/40'
                        : 'border border-[var(--line)] bg-[var(--input)] text-[var(--muted)] hover:text-[var(--fg)]',
                    )}
                  >
                    {codec}
                  </button>
                )
              })}
            </div>
          </div>

          <div className="space-y-2">
            <span className="block text-xs text-[var(--muted)]">字幕语言</span>
            <div className="flex flex-wrap gap-1.5">
              {RESOURCE_SUBTITLE_LANGUAGES.map((item) => {
                const active = tags.subtitle_languages.includes(item.value)
                return (
                  <button
                    key={item.value}
                    type="button"
                    onClick={() =>
                      setTags((prev) => ({
                        ...prev,
                        subtitle_languages: toggleValue(prev.subtitle_languages, item.value),
                      }))
                    }
                    className={cn(
                      'rounded-full px-2.5 py-1 text-xs transition-colors cursor-pointer',
                      active
                        ? 'bg-[var(--ok-bg)] text-[var(--ok)] border border-[var(--ok)]/30'
                        : 'border border-[var(--line)] bg-[var(--input)] text-[var(--muted)] hover:text-[var(--fg)]',
                    )}
                  >
                    {item.label}
                  </button>
                )
              })}
            </div>
          </div>

          <div className="space-y-2">
            <span className="block text-xs text-[var(--muted)]">字幕封装</span>
            <div className="flex flex-wrap gap-1.5">
              {RESOURCE_SUBTITLE_TYPES.map((item) => {
                const active = tags.subtitle_types.includes(item.value)
                return (
                  <button
                    key={item.value}
                    type="button"
                    onClick={() =>
                      setTags((prev) => ({
                        ...prev,
                        subtitle_types: toggleValue(prev.subtitle_types, item.value),
                      }))
                    }
                    className={cn(
                      'rounded-full px-2.5 py-1 text-xs transition-colors cursor-pointer',
                      active
                        ? 'bg-[var(--accent)]/20 text-[var(--accent)] border border-[var(--accent)]/40'
                        : 'border border-[var(--line)] bg-[var(--input)] text-[var(--muted)] hover:text-[var(--fg)]',
                    )}
                  >
                    {item.label}
                  </button>
                )
              })}
            </div>
          </div>

          <div className="space-y-1.5">
            <label htmlFor="res-note" className="block text-xs text-[var(--muted)]">
              备注
            </label>
            <Textarea
              id="res-note"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="补充说明（例如外挂字体包、洗版计划、合集备注…）"
            />
          </div>

          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setEditing(false)}>
              取消
            </Button>
            <Button type="submit" variant="primary" disabled={saveMutation.isPending}>
              {saveMutation.isPending ? '保存中…' : '保存资源'}
            </Button>
          </div>
        </form>
      )}
    </section>
  )
}
