import { Button } from './ui/Button'
import { NumberField } from './ui/NumberField'
import { Input } from './ui/Input'
import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { getOperation } from '../api/collections'
import { getCandidates, getSeasons, mediaSummary, replaceBindings, syncEmby } from '../api/media'
import type { BindingInput, MediaCandidate, WorkDetail } from '../api/types'
import { workKey } from '../api/works'
import { Icon } from './Icon'
import { TmdbLinkEditor } from './TmdbLinkEditor'
import { trapDialogFocus } from './dialogFocus'

type Target = BindingInput & {label: string}
const labels = {movie: '电影', series: '系列', season: '季'}

export function MediaEditor({work}: {work: WorkDetail}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const saveButton = useRef<HTMLButtonElement>(null)
  const [open, setOpen] = useState(false)
  const [text, setText] = useState(work.title)
  const [search, setSearch] = useState(work.title)
  const [series, setSeries] = useState<MediaCandidate | null>(null)
  const [offset, setOffset] = useState(0)
  const [draft, setDraft] = useState<Target[] | null>(null)
  const [validation, setValidation] = useState('')
  const targets = draft ?? work.bindings.map(binding => ({kind: binding.kind, emby_item_id: binding.emby_item_id ?? '',
    episode_start: binding.episode_start, episode_end: binding.episode_end,
    label: `${binding.kind === 'movie' ? '电影' : `第 ${binding.season_number} 季`}${binding.tmdb_id ? ` · TMDB ${binding.tmdb_id}` : ''}`}))
  const cache = useQueryClient()
  const invalidate = () => {
    for (const key of ['work', 'catalog', 'recommendations', 'integrations']) void cache.invalidateQueries({queryKey: [key]})
  }
  const query = useQuery({queryKey: ['media-candidates', work.id, search, series?.item_id, offset], enabled: open,
    queryFn: ({signal}) => series ? getSeasons(series.item_id, offset, signal) : getCandidates(work.id, search, offset, signal),
    retry: false, refetchOnWindowFocus: false})
  const save = useMutation({mutationFn: (value: Target[]) => replaceBindings(work.id, value.map(({label: _label, ...input}) => input)), retry: false,
    onSuccess: result => {
      cache.setQueryData<WorkDetail>(workKey(work.id), current => current ? {...current, bindings: result.bindings,
        media: {state: result.bindings.length ? 'unknown' : 'unlinked', stale: false, checked_at: null, last_known_state: null},
        links: {...current.links, emby: [], ...(current.links.tmdb_source === 'emby' ? {tmdb: [], tmdb_source: null} : {})}} : current)
      setDraft(null); setOpen(false); dialog.current?.close(); invalidate()
    }})
  useEffect(() => {if (save.isError) saveButton.current?.focus()}, [save.isError])
  const [operationId, setOperationId] = useState<string | null>(null)
  const polls = useRef(0)
  const refresh = useMutation({mutationFn: syncEmby, retry: false, onSuccess: result => {polls.current = 0; setOperationId(result.id); invalidate()}})
  const operation = useQuery({queryKey: ['media-operation', operationId], enabled: Boolean(operationId),
    queryFn: async ({signal}) => {
      const result = await getOperation(operationId!, signal)
      polls.current++
      return result
    }, retry: false, refetchInterval: query => ['succeeded', 'failed'].includes(query.state.data?.state ?? '') || polls.current >= 60 ? false : 1000})
  useEffect(() => {
    if (operation.data?.state === 'succeeded' || operation.data?.state === 'failed') {
      for (const key of ['work', 'catalog', 'recommendations', 'integrations']) void cache.invalidateQueries({queryKey: [key]})
    }
  }, [operation.data?.state, cache])
  const refreshing = refresh.isPending || Boolean(operationId && (!operation.data || ['queued', 'running'].includes(operation.data.state)) && !operation.error && polls.current < 60)
  function edit(values: Target[]) {setDraft(values); setValidation(''); save.reset()}
  function choose(item: MediaCandidate) {
    if (item.kind === 'series') {setSeries(item); setOffset(0); return}
    if (targets.length >= 20) {setValidation('最多关联 20 个目标。'); return}
    if (targets.some(x => x.emby_item_id === item.item_id && x.episode_start === null && x.episode_end === null)) {
      setValidation('该目标已在待保存列表中。'); return
    }
    edit([...targets, {kind: item.kind, emby_item_id: item.item_id, episode_start: null, episode_end: null,
      label: `${series ? `${series.name} · ` : ''}${item.name}${item.kind === 'season' ? ` · 第 ${item.season_number ?? '?'} 季` : ' · 电影'}`}])
  }
  function submit() {
    if (targets.some(x => !x.emby_item_id || (x.episode_start === null) !== (x.episode_end === null) ||
      (x.episode_start !== null && (!Number.isSafeInteger(x.episode_start) || x.episode_start < 0 || x.episode_end === null || !Number.isSafeInteger(x.episode_end) || x.episode_start > x.episode_end)))) {
      setValidation('集范围须同时填写起止编号，起点不能大于终点；失效目标请移除后重新选择。'); return
    }
    save.mutate(targets)
  }
  return <>
    <div className="media-actions">
      <Button variant="secondary" className="button secondary" onClick={() => {setOpen(true); dialog.current?.showModal()}}>关联媒体</Button>
      <TmdbLinkEditor work={work} />
      <Button variant="link" className="text-button" disabled={refreshing || !work.bindings.length} onClick={() => refresh.mutate()}>{refreshing ? '正在检查…' : '刷新入库状态'}</Button>
    </div>
    {work.bindings.length > 0 && <ul className="binding-summary">{work.bindings.map(binding => <li key={binding.id}>
      {binding.kind === 'movie' ? '电影' : `第 ${binding.season_number} 季`}{binding.episode_start !== null ? ` · 第 ${binding.episode_start}–${binding.episode_end} 集` : ''}
    </li>)}</ul>}
    {(refresh.error || operation.error) && <p className="notice error" role="alert">{(refresh.error ?? operation.error)?.message}</p>}
    {operation.data && <p className={operation.data.state === 'failed' ? 'notice error' : 'subtle'} role="status">{['succeeded', 'failed'].includes(operation.data.state) ? mediaSummary(operation.data) : polls.current >= 60 ? '检查仍在进行，可稍后再次刷新。' : '正在检查关联目标…'}</p>}
    <dialog ref={dialog} className="resource-dialog media-dialog" aria-labelledby="media-editor-title" onKeyDown={trapDialogFocus}
      onCancel={event => {if (save.isPending) event.preventDefault(); else setOpen(false)}}>
      <div className="dialog-heading"><div><p className="eyebrow">EMBY</p><h2 id="media-editor-title">关联媒体</h2></div>
        <Button variant="ghost" size="icon" className="icon-button" aria-label="关闭媒体关联" disabled={save.isPending} onClick={() => {setOpen(false); dialog.current?.close()}}><Icon name="close" /></Button></div>
      <p className="muted">选择电影或具体季；保存仅确认对应关系，入库情况需另行刷新。</p>
      <fieldset disabled={save.isPending}>
        <form className="media-search" onSubmit={event => {event.preventDefault(); if (text.trim() === search && !series && offset === 0) void query.refetch(); setSearch(text.trim()); setSeries(null); setOffset(0)}}>
          <label htmlFor="media-search">搜索 Emby</label><div><Input id="media-search" value={text} maxLength={200} onChange={event => setText(event.target.value)} />
            <Button variant="secondary" className="button secondary" type="submit" disabled={!text.trim()}>搜索</Button></div>
        </form>
        {series && <Button variant="link" className="text-button" onClick={() => {setSeries(null); setOffset(0)}}>← 返回名称候选</Button>}
        <div className="media-candidates" aria-live="polite">
          {query.isPending ? <p role="status">正在读取候选…</p> : query.isError ? <div className="notice error" role="alert"><p>{query.error.message}</p><Button variant="link" className="text-button" onClick={() => {void query.refetch()}}>重新读取</Button></div>
          : query.data && <>{series && <h3>{series.name} · 选择具体季</h3>}
            {query.data.items.length === 0 && <p className="muted">没有找到候选，可修改名称后再搜索。</p>}
            {query.data.items.map(item => <button className="media-candidate" key={item.item_id} onClick={() => choose(item)}>
              <span><strong>{item.name}</strong><small>{labels[item.kind]}{item.kind === 'season' ? ` ${item.season_number ?? '?'}` : ''}{item.year ? ` · ${item.year}` : ''}{item.tmdb_id ? ` · TMDB ${item.tmdb_id}` : ''}</small><small>{item.match_reason}</small></span>
              <span>{item.kind === 'series' ? '选季 →' : '添加 +'}</span></button>)}
            {query.data.total > 24 && <div className="media-pagination"><Button variant="link" className="text-button" disabled={offset === 0} onClick={() => setOffset(offset - 24)}>上一页</Button><span>{offset + 1}–{Math.min(offset + 24, query.data.total)} / {query.data.total}</span><Button variant="link" className="text-button" disabled={offset + 24 >= query.data.total} onClick={() => setOffset(offset + 24)}>下一页</Button></div>}
          </>}
        </div>
        <h3>待保存的关联 <span className="subtle">{targets.length} / 20</span></h3>
        {!targets.length && <p className="muted">尚无关联。清空列表后保存可解除已有关系。</p>}
        <ul className="media-targets">{targets.map((target, index) => <li key={`${target.emby_item_id}-${index}`}><div className="media-target-heading"><strong>{target.label}</strong>
          <Button variant="link" className="text-button" aria-label={`移除${target.label}`} onClick={() => edit(targets.filter((_, i) => i !== index))}>移除</Button></div>
          {target.kind === 'season' && <div className="episode-range"><span>集范围（可选）</span>
            <NumberField label="起始集" disabled={save.isPending} value={target.episode_start} onValueChange={value => edit(targets.map((x, i) => i === index ? {...x, episode_start: value} : x))} />
            <NumberField label="结束集" disabled={save.isPending} value={target.episode_end} onValueChange={value => edit(targets.map((x, i) => i === index ? {...x, episode_end: value} : x))} /></div>}
        </li>)}</ul>
        {validation && <p className="notice error" role="alert">{validation}</p>}{save.error && <p className="notice error" role="alert">{save.error.message}</p>}
        <div className="dialog-actions"><Button variant="link" className="text-button" disabled={draft === null} onClick={() => {setDraft(null); setValidation(''); save.reset()}}>还原修改</Button><Button ref={saveButton} variant="default" className="button primary" disabled={draft === null} onClick={submit}>{save.isPending ? '保存中…' : '保存关联'}</Button></div>
      </fieldset>
    </dialog>
  </>
}
