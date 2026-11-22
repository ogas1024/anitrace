import { DisclosureSummary } from './ui/DisclosureSummary'
import { Button } from './ui/Button'
import { Select } from './ui/Select'
import { Checkbox } from './ui/Checkbox'
import { useEffect, useId, useRef, useState } from 'react'
import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { getEpisodes, getWatching, watchingKey } from '../api/history'
import type { EpisodeIdentity, Run, TimelineItem, WatchTime } from '../api/historyTypes'
import { WatchTimeField } from './WatchTimeField'
import { episodeLabel, nowTime, timeLabel } from './historyPresentation'
import { trapDialogFocus } from './dialogFocus'
import { HistoryFeedback, useHistoryMutation } from './useHistoryMutation'
import { useCollectionFeedback } from './CollectionFeedback'
import { historyPendingFor, historyResolutionFor } from '../api/history'
import { Icon } from './Icon'

export type HistoryEdit = {mode: 'record'; kind?: 'episode_completed' | 'work_completed'} | {mode: 'edit'; item: TimelineItem} | {mode: 'run'; run: Run}
type HistoryWork = {id: string; title: string}
export function useHistoryEditor() {
  const [state, setState] = useState<{work: HistoryWork; edit: HistoryEdit; key: string} | null>(null)
  const [open, setOpen] = useState(false)
  const targetFor = (work: HistoryWork, edit: HistoryEdit) => `${work.id}:${edit.mode}:${edit.mode === 'edit' ? edit.item.id : edit.mode === 'run' ? edit.run.id : edit.mode === 'record' ? edit.kind ?? '' : ''}`
  return {state, open, matches: (work: HistoryWork, edit: HistoryEdit) => state?.key === targetFor(work, edit), launch: (work: HistoryWork, edit: HistoryEdit) => {
    const target = targetFor(work, edit)
    setState(current => current?.key === target ? current : {work, edit, key: target}); setOpen(true)
  }, close: (saved = false) => {setOpen(false); if (saved) setState(null)}}
}
export function HistoryEditor({work, edit, open, onClose}: {work: HistoryWork; edit: HistoryEdit; open: boolean; onClose: (saved?: boolean) => void}) {
  const titleId = useId()
  const announce = useCollectionFeedback()
  const dialog = useRef<HTMLDialogElement>(null)
  const form = useRef<HTMLFormElement>(null)
  const mutation = useHistoryMutation(work.id)
  const initialResolution = useRef(mutation.resolution)
  const watching = useQuery({queryKey: watchingKey(work.id), queryFn: ({signal}) => getWatching(work.id, 0, signal), retry: false, refetchOnWindowFocus: false})
  const runPages = useInfiniteQuery({queryKey: ['watching', work.id, 'editor-runs'], enabled: open, initialPageParam: 0,
    queryFn: ({pageParam, signal}) => getWatching(work.id, pageParam, signal),
    getNextPageParam: last => last.offset + last.runs.length < last.total ? last.offset + last.runs.length : undefined, retry: false, refetchOnWindowFocus: false})
  const availableRuns = runPages.data?.pages.flatMap(page => page.runs) ?? watching.data?.runs ?? []
  const [time, setTime] = useState<WatchTime>(() => edit.mode === 'edit' ? edit.item.watch_time : edit.mode === 'run' ? edit.run.start_time : {precision: 'unknown'})
  const [endTime, setEndTime] = useState<WatchTime>(() => edit.mode === 'run' ? edit.run.end_time : {precision: 'unknown'})
  const [result, setResult] = useState<'completed' | 'abandoned' | 'unknown'>(() => edit.mode === 'run' ? edit.run.result ?? 'unknown' : 'unknown')
  const [kind, setKind] = useState<'episode_completed' | 'work_completed'>(() => edit.mode === 'edit' && edit.item.item_type === 'record' && edit.item.kind === 'episode_completed' ? 'episode_completed' : edit.mode === 'record' ? edit.kind ?? 'work_completed' : 'work_completed')
  const [episodeId, setEpisodeId] = useState(() => edit.mode === 'edit' && edit.item.item_type === 'record' ? String(edit.item.episode_id ?? '') : '')
  const [runId, setRunId] = useState<string | null>(() => edit.mode === 'edit' && edit.item.item_type === 'record' ? edit.item.run_id : null)
  const selectedRun = runId
  const [syncEpisode, setSyncEpisode] = useState(false)
  const needsEpisode = (edit.mode === 'record' && kind === 'episode_completed') || (edit.mode === 'edit' && edit.item.item_type === 'record' && edit.item.kind === 'episode_completed')
  const [loadChapters, setLoadChapters] = useState(edit.mode !== 'edit' && needsEpisode)
  const episodes = useInfiniteQuery({queryKey: ['episodes', work.id, selectedRun], enabled: loadChapters && open,
    initialPageParam: 0, queryFn: ({pageParam, signal}) => getEpisodes(work.id, selectedRun, pageParam, signal),
    getNextPageParam: last => last.offset + last.items.length < last.total ? last.offset + last.items.length : undefined,
    retry: false, refetchOnWindowFocus: false, staleTime: 60_000,
  })
  const known = new Map<number, EpisodeIdentity>((watching.data?.episodes ?? []).map(ep => [ep.episode_id, ep]))
  if (edit.mode === 'edit' && edit.item.item_type === 'record' && edit.item.episode) known.set(edit.item.episode.episode_id, edit.item.episode)
  const chapters = episodes.data?.pages.flatMap(page => page.items) ?? []
  chapters.forEach(ep => known.set(ep.episode_id, ep))
  const selectedChapter = chapters.find(ep => ep.episode_id === Number(episodeId))
  const chapterLabel = selectedChapter?.episode_status ? {completed: '历来已看', wish: '想看', dropped: '已抛弃', uncollected: '未收藏'}[selectedChapter.episode_status] : '状态未知'
  const locked = mutation.busy || Boolean(mutation.pending)
  const title = edit.mode === 'run' ? '修正本轮' : edit.mode === 'edit' ? '修正观看记录' : '补录观看'
  useEffect(() => {
    if (!open) return
    const previous = document.activeElement
    if (open) dialog.current?.showModal()
    return () => {if (previous instanceof HTMLElement && previous.isConnected) previous.focus()}
  }, [open])
  function close() {if (!mutation.busy) {dialog.current?.close(); onClose(saved)}}
  async function submit() {
    if (locked || !form.current?.reportValidity()) return
    const root = `/works/${encodeURIComponent(work.id)}`
    let path = '', method = 'POST', remote = false, body: object
    if (edit.mode === 'edit') {
      if (edit.item.item_type === 'baseline') {path = `${root}/watch-baseline`; method = 'PUT'; body = {previously_watched: true, watch_time: time, expected_revision: edit.item.revision}}
      else {path = `/watch-records/${edit.item.id}`; method = 'PATCH'; body = {watch_time: time, run_id: selectedRun, ...(edit.item.kind === 'episode_completed' ? {episode_id: Number(episodeId)} : {}), expected_revision: edit.item.revision}}
    } else if (edit.mode === 'run') {
      path = `/watch-runs/${edit.run.id}`; method = 'PATCH'
      body = {expected_revision: edit.run.revision, start_time: time, ...(edit.run.state === 'ended' ? {end_time: endTime, result} : {})}
    } else {
      path = `${root}/watch-records`; remote = kind === 'episode_completed' && syncEpisode
      body = {kind, watch_time: time, run_id: selectedRun, episode_id: kind === 'episode_completed' ? Number(episodeId) : null, sync_episode: remote, ...(remote ? {expected_episode_revision: episodes.data?.pages[0]?.episode_revision} : {})}
    }
    try {
      await mutation.save.mutateAsync({path, method, body, remote})
      // Keep the confirmed result visible; closing does not submit a second request.
      setSaved(true)
      const resolution = historyResolutionFor(work.id)?.result
      if (!historyPendingFor(work.id) && (!resolution || !('state' in resolution) || resolution.state === 'succeeded')) {dialog.current?.close(); onClose(true); announce('已记下这次观看')}
    } catch {form.current?.querySelector<HTMLElement>('[role="alert"]')?.focus()}
  }
  const [saved, setSaved] = useState(false)
  useEffect(() => {
    if (mutation.ownedResolution && mutation.resolution && mutation.resolution !== initialResolution.current && !mutation.pending && !mutation.busy && mutation.resolution.local_result !== 'pending') {
      setSaved(true)
    }
  }, [mutation.ownedResolution, mutation.resolution, mutation.pending, mutation.busy])
  const currentMissing = selectedRun && !availableRuns.some(run => run.id === selectedRun)
  return <dialog ref={dialog} className="resource-dialog history-dialog" aria-labelledby={titleId} onKeyDown={trapDialogFocus} onCancel={e => {e.preventDefault(); close()}}>
    <div className="dialog-heading"><div><h2 id={titleId}>{title}</h2><p className="muted">{work.title}</p></div><Button type="button" variant="ghost" size="icon" className="icon-button" aria-label="关闭观看编辑器" disabled={mutation.busy} onClick={close}><Icon name="close" size={20} /></Button></div>
    <form ref={form} onSubmit={e => {e.preventDefault(); void submit()}}>
      <fieldset disabled={locked || saved}>
        {edit.mode === 'record' && <label>记录内容<Select aria-label="记录内容" disabled={locked || saved} value={kind} onValueChange={value => {const next = value as typeof kind; setKind(next); if (next === 'episode_completed') {setLoadChapters(true); setTime(nowTime())}}} options={[{value: 'work_completed', label: '一次整部看完'}, {value: 'episode_completed', label: '看完一集（含零散重看）'}]} /></label>}
        {(edit.mode === 'record' || (edit.mode === 'edit' && edit.item.item_type === 'record')) && <>
          <details className="history-assignment"><DisclosureSummary>归入某次观看</DisclosureSummary><label>所属轮次<Select aria-label="所属轮次" disabled={locked || saved} value={selectedRun ?? ''} onValueChange={value => setRunId(value || null)} options={[{value: '', label: '独立记录（不归入整部观看）'}, ...(currentMissing ? [{value: selectedRun ?? '', label: '已选历史轮次'}] : []), ...availableRuns.map(run => ({value: run.id, label: `${timeLabel(run.start_time)} · ${run.state === 'active' ? '进行中' : run.state === 'paused' ? '已暂停' : '已结束'}`}))]} /></label></details>
          {runPages.hasNextPage && <Button type="button" variant="link" className="text-button" disabled={runPages.isFetchingNextPage} onClick={() => {void runPages.fetchNextPage()}}>更多历史轮次</Button>}
          {(watching.isError || runPages.isError) && <p role="alert">轮次读取失败，已有选择与草稿保留。<Button type="button" variant="link" className="text-button" onClick={() => {void watching.refetch(); void runPages.refetch()}}>重读轮次</Button></p>}
        </>}
        {needsEpisode && <>
          <label>章节<Select aria-label="章节" disabled={locked || saved} required value={episodeId} onValueChange={setEpisodeId} options={[{value: '', label: '请选择实际章节', disabled: true}, ...[...known.values()].map(ep => ({value: String(ep.episode_id), label: episodeLabel(ep)}))]} /></label>
          {!loadChapters && <Button type="button" variant="link" className="text-button" onClick={() => setLoadChapters(true)}>读取其他章节</Button>}
          {episodes.isPending && loadChapters && <p role="status">正在读取章节…</p>}
          {(episodes.isError || episodes.data?.pages.some(p => p.stale)) && <p className="notice error" role="alert">章节刷新未完成；保留已核验章节与草稿。<Button type="button" variant="link" className="text-button" onClick={() => {void episodes.refetch()}}>重读章节</Button></p>}
          {episodes.hasNextPage && <Button type="button" variant="link" className="text-button" disabled={episodes.isFetchingNextPage} onClick={() => {void episodes.fetchNextPage()}}>更多章节</Button>}
          {selectedChapter && <p className="muted">Bangumi：{chapterLabel} · 本轮：{selectedChapter.run_completed ? '有完成记录' : '无完成记录'}；两者分别保留。</p>}
        </>}
        <WatchTimeField disabled={locked || saved} value={time} onChange={setTime} />
        {edit.mode === 'run' && edit.run.state === 'ended' && <><h3>本轮结束时间</h3><WatchTimeField disabled={locked || saved} value={endTime} onChange={setEndTime} /><label>本轮结果<Select aria-label="本轮结果" disabled={locked || saved} value={result} onValueChange={value => setResult(value as typeof result)} options={[{value: 'unknown', label: '结果待补充'}, {value: 'completed', label: '实际看完'}, {value: 'abandoned', label: '放弃'}]} /></label></>}
        {edit.mode === 'record' && <p className="muted">补录只保存观看经历；整部补录不改变当前收藏状态。</p>}
        {edit.mode === 'record' && kind === 'episode_completed' && <label className="history-checkbox"><Checkbox checked={syncEpisode} disabled={locked || saved || !episodes.data || episodes.data.pages.some(p => p.stale)} onCheckedChange={setSyncEpisode} />同时将这一集在 Bangumi 标为看过</label>}

      </fieldset>
      {mutation.save.isError && <p className="notice error" tabIndex={-1} role="alert">{mutation.save.error.message} 修改草稿已保留。{edit.mode === 'edit' || edit.mode === 'run' ? ' 若记录已在别处修改，请关闭后重新打开，再核对新内容。' : ''}</p>}
      <HistoryFeedback mutation={mutation} episodes={[...known.values()]} quiet onRecovered={result => {if (result.local_result !== 'pending') {setSaved(true)}}} />
      {!saved && !locked && <Button type="button" variant="link" className="text-button" onClick={() => {dialog.current?.close(); onClose(true)}}>还原草稿</Button>}
      <div className="dialog-actions"><Button type="button" variant="secondary" className="button secondary" disabled={mutation.busy} onClick={close}>{saved ? '完成' : '关闭并保留草稿'}</Button>{!saved && <Button variant="default" className="button primary" type="submit" disabled={locked || (syncEpisode && !episodes.data)}>{mutation.busy ? '保存中…' : edit.mode === 'edit' || edit.mode === 'run' ? '保存修正' : '记下这次观看'}</Button>}</div>
    </form>
  </dialog>
}
