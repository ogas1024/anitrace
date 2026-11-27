import { useRef, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import type { WorkDetail } from '../api/types'
import { setWorkTmdb, workKey } from '../api/works'
import { Icon } from './Icon'
import { trapDialogFocus } from './dialogFocus'
import { Button } from './ui/Button'
import { Input } from './ui/Input'

export function TmdbLinkEditor({work}: {work: WorkDetail}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [draft, setDraft] = useState('')
  const cache = useQueryClient()
  const save = useMutation({
    mutationFn: (url: string | null) => setWorkTmdb(work.id, url),
    retry: false,
    onSuccess: links => {
      cache.setQueryData<WorkDetail>(workKey(work.id), current => current ? {
        ...current, links: {...current.links, tmdb: links.tmdb, tmdb_source: links.tmdb_source},
      } : current)
      dialog.current?.close()
    },
  })
  const current = work.links.tmdb
  const source = work.links.tmdb_source
  function open() {
    setDraft(current.length === 1 ? current[0].url : '')
    save.reset()
    dialog.current?.showModal()
  }
  return <>
    <Button variant="ghost" className="edit-link" aria-label="编辑 TMDB 链接" onClick={open}>
      <Icon data-icon="inline-start" name="edit" size={15} />编辑
    </Button>
    <dialog ref={dialog} className="resource-dialog" aria-labelledby="tmdb-heading" onKeyDown={trapDialogFocus}
      onCancel={event => { if (save.isPending) event.preventDefault() }}>
      <div className="dialog-heading">
        <div><h2 id="tmdb-heading">编辑 TMDB 链接</h2>
          <p className="muted">{source === 'manual' ? '当前使用你保存的链接。' :
            source === 'emby' ? '当前链接来自已关联的 Emby 媒体。' :
            source === 'tmdb' ? '当前链接来自 TMDB 官方搜索。' :
            source === 'wikidata' ? '当前链接由 Bangumi 条目自动匹配。' : '暂未找到对应的 TMDB 条目。'}</p>
        </div>
        <Button variant="ghost" size="icon" aria-label="关闭" disabled={save.isPending} onClick={() => dialog.current?.close()}><Icon name="close" /></Button>
      </div>
      <form onSubmit={event => {event.preventDefault(); if (!save.isPending) save.mutate(draft.trim())}}>
        <fieldset disabled={save.isPending}>
          <label htmlFor="tmdb-url">TMDB 条目网址</label>
          <Input id="tmdb-url" type="url" required autoFocus maxLength={2048} value={draft}
            placeholder="https://www.themoviedb.org/…" onChange={event => {setDraft(event.target.value); save.reset()}} />
          <p className="field-hint">支持电影、剧集或某一季的网址。保存后优先显示这个链接。</p>
          {save.isError && <p role="alert" className="notice error">{save.error.message}</p>}
          <div className="dialog-actions">
            {source === 'manual' && <Button type="button" variant="link" onClick={() => save.mutate(null)}>恢复自动匹配</Button>}
            <Button type="submit" className="button primary" disabled={!draft.trim()}>{save.isPending ? '保存中…' : '保存链接'}</Button>
          </div>
        </fieldset>
      </form>
    </dialog>
  </>
}
