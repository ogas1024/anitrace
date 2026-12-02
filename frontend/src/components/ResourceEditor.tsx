import { DisclosureSummary } from './ui/DisclosureSummary'
import { Button } from './ui/Button'
import { Input, Textarea } from './ui/Input'
import { useEffect, useRef, useState } from 'react'
import type { RefObject } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'

import { trapDialogFocus } from './dialogFocus'
import { ApiError } from '../api/client'
import type { ResourceInput, WorkDetail } from '../api/types'
import { inspectResource, replaceResource, workKey } from '../api/works'
import { Icon } from './Icon'
import { ResourceTagsEditor, TagChips } from './ResourceTagsEditor'
import { changeSource, emptyTags, canInspectUrl, normalizedInput, resourceInput } from './resourceDraft'


export function ResourceEditor({ work, dialogRef }: {
  work: WorkDetail
  dialogRef: RefObject<HTMLDialogElement | null>
}) {
  const [draft, setDraft] = useState<ResourceInput | null>(null)
  const value = draft ?? resourceInput(work.resource)
  const sourceUrl = value.source_url ?? ''
  const note = value.note
  const [inspecting, setInspecting] = useState(false)
  const [inspectError, setInspectError] = useState('')
  const [unsupportedSource, setUnsupportedSource] = useState(false)
  const [warnings, setWarnings] = useState<string[]>([])
  const inspection = useRef<AbortController | null>(null)
  const generation = useRef(0)
  const lastUrlAttempt = useRef('')
  const lastTitleAttempt = useRef('')
  useEffect(() => () => { generation.current++; inspection.current?.abort() }, [])
  const cache = useQueryClient()
  const save = useMutation({
    mutationFn: (value: ResourceInput) => replaceResource(work.id, value),
    retry: false,
    onSuccess: (resource) => {
      setDraft(null)
      setInspectError('')
      setWarnings([])
      setUnsupportedSource(false)
      // Confirmed server data only; errors keep the editor and draft intact.
      cache.setQueryData<WorkDetail>(workKey(work.id), (current) => (
        current ? { ...current, resource } : current
      ))
      dialogRef.current?.close()
    },
  })
  const dirty = JSON.stringify(value) !== JSON.stringify(resourceInput(work.resource))
  const savedUrl = work.resource.source_url
  const savedTitle = work.resource.source_title?.trim()
  const domain = savedUrl ? new URL(savedUrl).hostname : null
  const searchTitle = work.title.trim() || work.original_title.trim()

  function close() {
    if (!save.isPending) { cancelInspection(); dialogRef.current?.close() }
    // Closing (including Escape) retains the draft until explicit restore/save.
  }

  function cancelInspection() {
    generation.current++
    inspection.current?.abort()
    inspection.current = null
    setInspecting(false)
  }

  function edit(next: ResourceInput) {
    cancelInspection()
    setDraft(next)
    setInspectError('')
    setWarnings([])
    save.reset()
  }

  async function inspect(mode: 'url' | 'title', explicit = false) {
    const input = mode === 'url' ? sourceUrl : value.source_title ?? ''
    const lastAttempt = mode === 'url' ? lastUrlAttempt : lastTitleAttempt
    if (inspection.current || !input.trim() || (!explicit && lastAttempt.current === input)) return
    if (mode === 'url' && !canInspectUrl(input)) return
    lastAttempt.current = input
    const controller = new AbortController()
    inspection.current = controller
    const requestGeneration = ++generation.current
    setInspecting(true)
    setInspectError('')
    setUnsupportedSource(false)
    setWarnings([])
    try {
      const result = await inspectResource(mode === 'url' ? {source_url: input} : {title: input}, controller.signal)
      // URL/title edits, closing or unmounting invalidate late responses.
      if (requestGeneration !== generation.current) return
      lastTitleAttempt.current = result.source_title
      setDraft(current => ({...(current ?? resourceInput(work.resource)), source_title: result.source_title, tags: result.tags}))
      setWarnings(result.warnings)
      save.reset()
    } catch (error) {
      if (requestGeneration === generation.current) {
        setInspectError(error instanceof Error ? error.message : '读取失败，可以手动粘贴标题。')
        setUnsupportedSource(error instanceof ApiError && error.code === 'SOURCE_UNSUPPORTED')
      }
    } finally {
      if (requestGeneration === generation.current) { inspection.current = null; setInspecting(false) }
    }
  }

  return <section id="resource" className="resource-section" aria-labelledby="resource-heading">
    <div className="section-heading">
      <h2 id="resource-heading">当前资源</h2>
      <button className="edit-link" aria-label="编辑当前资源" onClick={() => dialogRef.current?.showModal()}>
        <Icon data-icon="inline-start" name="edit" size={15} />{dirty ? '继续编辑' : '编辑'}
      </button>
    </div>

    <div className="resource-summary">
      <span className="resource-symbol"><Icon name="link" size={23} /></span>
      <div className="resource-description">
        {savedUrl
          ? <a className="source-link" href={savedUrl} target="_blank" rel="noopener noreferrer">
              <span>{savedTitle || domain}</span><Icon name="arrow" size={16} />
            </a>
          : <h3>还没有记录来源</h3>}
        {savedUrl && savedTitle && <p className="muted source-domain">{domain}</p>}
        {searchTitle && <nav className="resource-search" aria-label="搜索条目资源">
          <span>搜索资源</span>
          <a href={`https://dmhy.org/topics/list?${new URLSearchParams({keyword: searchTitle})}`} target="_blank" rel="noopener noreferrer">
            动漫花园<Icon name="external" size={13} />
          </a>
          <a href={`https://mikanani.me/Home/Search?${new URLSearchParams({searchstr: searchTitle})}`} target="_blank" rel="noopener noreferrer">
            蜜柑计划<Icon name="external" size={13} />
          </a>
        </nav>}
      </div>
    </div>
    <TagChips tags={work.resource.tags} />
    {work.resource.source_title && <details className="saved-title"><DisclosureSummary>查看原始标题</DisclosureSummary><p>{work.resource.source_title}</p></details>}
    {work.resource.note && <p className="saved-note">{work.resource.note}</p>}
    <div className="resource-footnote">
      <span>{dirty ? '有未保存的草稿' : '只保留当前版本'}</span>
      {work.resource.updated_at && <time dateTime={work.resource.updated_at}>
        {new Date(work.resource.updated_at).toLocaleString('zh-CN', {month:'short', day:'numeric', hour:'2-digit', minute:'2-digit'})} 更新
      </time>}
    </div>
    <p className="save-feedback" role="status">{save.isSuccess && !dirty ? '已保存当前资源。' : ''}</p>

    <dialog ref={dialogRef} className="resource-dialog" aria-labelledby="editor-heading"
      onKeyDown={trapDialogFocus}
      onCancel={(event) => { if (save.isPending) event.preventDefault(); else cancelInspection() }}
      onClick={(event) => {
        if (event.target !== event.currentTarget) return
        const box = event.currentTarget.getBoundingClientRect()
        if (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom) close()
      }}>
      <div className="dialog-heading">
        <div><h2 id="editor-heading">编辑当前资源</h2><p className="muted">记录来源与版本，换版时直接更新。</p></div>
        <Button variant="ghost" size="icon" className="icon-button" aria-label="关闭编辑，保留草稿" disabled={save.isPending} onClick={close}><Icon name="close" /></Button>
      </div>
      <form onSubmit={(event) => {
        event.preventDefault()
        if (!save.isPending && !inspecting) save.mutate(normalizedInput(value))
      }}>
        <fieldset disabled={save.isPending}>
          <label htmlFor="source-url">来源链接</label>
          <Input id="source-url" type="url" value={sourceUrl} maxLength={4096} autoFocus
            autoComplete="off" placeholder="https://example.com/resource" aria-describedby="source-help"
            onChange={(event) => { edit(changeSource(value, event.target.value)); lastUrlAttempt.current = ''; lastTitleAttempt.current = '' }}
            onBlur={() => { if (sourceUrl !== (work.resource.source_url ?? '')) void inspect('url') }} />
          <p id="source-help" className="field-hint">支持的资源页会自动读取标题，其他来源可粘贴标题；换链接会清空旧标题和标签。</p>
          {canInspectUrl(sourceUrl) && <Button type="button" variant="link" className="text-button read-title" disabled={inspecting}
            onClick={() => void inspect('url', true)}>{inspecting ? '正在读取标题…' : '重新读取标题与标签'}</Button>}
          {inspectError && <p className={unsupportedSource ? 'notice' : 'notice error'} role={unsupportedSource ? 'status' : 'alert'}>{inspectError}</p>}
          <label htmlFor="source-title">帖子标题 <span className="optional">可粘贴</span></label>
          <Textarea id="source-title" className="source-title-input" rows={2} maxLength={1000}
            value={value.source_title ?? ''} disabled={inspecting} placeholder="[发布组] 作品名 [1080p HEVC][简繁内封]"
            onChange={event => { edit({...value, source_title:event.target.value || null, tags:emptyTags()}); lastTitleAttempt.current = '' }}
            onBlur={() => { if (value.source_title !== work.resource.source_title) void inspect('title') }} />
          <div className="title-tools"><span className="subtle" role="status">{inspecting ? '识别中…' : '标签来自标题，可修正；尚未核验媒体文件。'}</span>
            <Button type="button" variant="link" className="text-button" disabled={inspecting || !value.source_title?.trim()}
              onClick={() => void inspect('title', true)}>重新解析</Button></div>
          <TagChips tags={value.tags} />
          {warnings.length > 0 && <ul className="parse-warnings">{warnings.map(message => <li key={message}>{message}</li>)}</ul>}
          <ResourceTagsEditor tags={value.tags} disabled={inspecting || save.isPending}
            onChange={tags => { setDraft({...value, tags}); save.reset() }} />
          <label htmlFor="resource-note">备注 <span className="optional">可选</span></label>
          <Textarea id="resource-note" value={note} maxLength={2000} rows={4}
            placeholder="未列出的信息，或挑选这个版本的原因。"
            onChange={(event) => { setDraft({...value, note:event.target.value}); save.reset() }} />
          <div className="editor-utilities">
            <Button type="button" variant="link" className="text-button" disabled={!dirty} onClick={() => {cancelInspection(); setDraft(null); setWarnings([]); setInspectError(''); lastUrlAttempt.current = ''; lastTitleAttempt.current = ''; save.reset()}}>还原修改</Button>
            <Button type="button" variant="link" className="text-button" disabled={!sourceUrl && !note && !value.source_title && JSON.stringify(value.tags) === JSON.stringify(emptyTags())}
              onClick={() => {edit({source_url:null,note:'',source_title:null,tags:emptyTags()}); lastUrlAttempt.current = ''; lastTitleAttempt.current = ''}}>清空内容</Button>
          </div>
          {save.isError && <div className="notice error" role="alert">
            <p>{save.error.message}</p>
            {save.error instanceof ApiError && save.error.requestId && <small>请求编号：{save.error.requestId}</small>}
          </div>}
          <div className="dialog-actions">
            <span className="subtle">{dirty ? '修改尚未保存' : '与已保存内容一致'}</span>
            <Button variant="default" className="button primary" type="submit" disabled={!dirty || inspecting}>{save.isPending ? '保存中…' : '保存修改'}</Button>
          </div>
        </fieldset>
      </form>
    </dialog>
  </section>
}
