import { useEffect, useId, useRef, useState } from 'react'
import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { getEpisodes, getWatching, watchingKey } from '../api/history'
import type { EpisodeIdentity, Run, TimelineItem, WatchAction, WatchTime } from '../api/historyTypes'
import type { WorkCard } from '../api/types'
import { WatchTimeField } from './WatchTimeField'
import { episodeLabel, nowTime, timeLabel, todayTime } from './historyPresentation'
import { trapDialogFocus } from './dialogFocus'
import { HistoryFeedback, useHistoryMutation } from './useHistoryMutation'
import { useCollectionFeedback } from './CollectionFeedback'
import { historyPendingFor, historyResolutionFor } from '../api/history'
import { Icon } from './Icon'

export type HistoryEdit = {mode: 'action'; action: WatchAction; run: Run | null} | {mode: 'record'; kind?: 'episode_completed' | 'work_completed'} | {mode: 'resume'} | {mode: 'edit'; item: TimelineItem} | {mode: 'run'; run: Run}
type HistoryWork = {id: string; title: string; collection?: WorkCard['collection']}
export function useHistoryEditor() {
  const [state, setState] = useState<{work: HistoryWork; edit: HistoryEdit; key: string} | null>(null)
  const [open, setOpen] = useState(false)
  const targetFor = (work: HistoryWork, edit: HistoryEdit) => `${work.id}:${edit.mode}:${edit.mode === 'edit' ? edit.item.id : edit.mode === 'run' ? edit.run.id : edit.mode === 'action' ? edit.action + (edit.run?.id ?? '') : edit.mode === 'record' ? edit.kind ?? '' : ''}`
  return {state, open, matches: (work: HistoryWork, edit: HistoryEdit) => state?.key === targetFor(work, edit), launch: (work: HistoryWork, edit: HistoryEdit) => {
    const target = targetFor(work, edit)
    setState(current => current?.key === target ? current : {work, edit, key: target}); setOpen(true)
  }, close: (saved = false) => {setOpen(false); if (saved) setState(null)}}
}
const actionLabels: Record<WatchAction, string> = {start: '开始观看', rewatch: '再次观看', pause: '暂停追番', resume: '继续本轮', finish: '本轮看完', abandon: '放弃本轮'}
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
  const [time, setTime] = useState<WatchTime>(() => edit.mode === 'edit' ? edit.item.watch_time : edit.mode === 'run' ? edit.run.start_time : edit.mode === 'record' ? {precision: 'unknown'} : edit.mode === 'action' && edit.action === 'finish' ? todayTime() : nowTime())
  const [endTime, setEndTime] = useState<WatchTime>(() => edit.mode === 'run' ? edit.run.end_time : {precision: 'unknown'})
  const [result, setResult] = useState<'completed' | 'abandoned' | 'unknown'>(() => edit.mode === 'run' ? edit.run.result ?? 'unknown' : 'unknown')
  const [kind, setKind] = useState<'episode_completed' | 'work_completed'>(() => edit.mode === 'edit' && edit.item.item_type === 'record' && edit.item.kind === 'episode_completed' ? 'episode_completed' : edit.mode === 'record' ? edit.kind ?? 'work_completed' : 'work_completed')
  const [episodeId, setEpisodeId] = useState(() => edit.mode === 'edit' && edit.item.item_type === 'record' ? String(edit.item.episode_id ?? '') : '')
  const [runId, setRunId] = useState<string | null>(() => edit.mode === 'edit' && edit.item.item_type === 'record' ? edit.item.run_id : edit.mode === 'record' ? null : watching.data?.current_run?.id ?? null)
  const selectedRun = runId
  const [syncEpisode, setSyncEpisode] = useState(false)
  const [position, setPosition] = useState('')
  const resumeRevision = useRef<number | null>(null)
  if (resumeRevision.current === null && watching.data) resumeRevision.current = watching.data.resume_point?.revision ?? 0
  const [chapterStatus, setChapterStatus] = useState<'uncollected' | 'wish' | 'completed' | 'dropped'>('completed')
  const [progressSaved, setProgressSaved] = useState(false)
  const [updateChapter, setUpdateChapter] = useState(false)
  const [selectedEpisodes, setSelectedEpisodes] = useState<number[]>([])
  const needsEpisode = edit.mode === 'resume' || (edit.mode === 'record' && kind === 'episode_completed') || (edit.mode === 'edit' && edit.item.item_type === 'record' && edit.item.kind === 'episode_completed')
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
  const title = edit.mode === 'action' ? actionLabels[edit.action] : edit.mode === 'resume' ? '已经看到' : edit.mode === 'run' ? '修正本轮' : edit.mode === 'edit' ? '修正观看记录' : '补录观看'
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
    if (edit.mode === 'action') {
      if (!work.collection) return
      path = `${root}/watch-actions`; remote = true
      body = {action: edit.action, watch_time: time, expected_collection_revision: work.collection.revision, run_id: edit.run?.id ?? null, expected_revision: edit.run?.revision ?? null}
    } else if (edit.mode === 'edit') {
      if (edit.item.item_type === 'baseline') {path = `${root}/watch-baseline`; method = 'PUT'; body = {previously_watched: true, watch_time: time, expected_revision: edit.item.revision}}
      else {path = `/watch-records/${edit.item.id}`; method = 'PATCH'; body = {watch_time: time, run_id: selectedRun, ...(edit.item.kind === 'episode_completed' ? {episode_id: Number(episodeId)} : {}), expected_revision: edit.item.revision}}
    } else if (edit.mode === 'run') {
      path = `/watch-runs/${edit.run.id}`; method = 'PATCH'
      body = {expected_revision: edit.run.revision, start_time: time, ...(edit.run.state === 'ended' ? {end_time: endTime, result} : {})}
    } else if (edit.mode === 'resume') {
      path = `${root}/resume-point`; method = 'PUT'
      body = {run_id: selectedRun, episode_id: Number(episodeId), position_seconds: position === '' ? null : Number(position) * 60, expected_revision: resumeRevision.current ?? 0}
    } else {
      path = `${root}/watch-records`; remote = kind === 'episode_completed' && syncEpisode
      body = {kind, watch_time: time, run_id: selectedRun, episode_id: kind === 'episode_completed' ? Number(episodeId) : null, sync_episode: remote, ...(remote ? {expected_episode_revision: episodes.data?.pages[0]?.episode_revision} : {})}
    }
    try {
      if (!(edit.mode === 'resume' && progressSaved)) {
        await mutation.save.mutateAsync({path, method, body, remote})
        if (edit.mode === 'resume') setProgressSaved(true)
      }
      if (edit.mode === 'resume' && updateChapter && selectedEpisodes.length) {
        await mutation.save.mutateAsync({path: `${root}/episode-collection`, method: 'PUT', remote: true, body: {episode_ids: selectedEpisodes, status: chapterStatus, expected_episode_revision: episodes.data?.pages[0]?.episode_revision}})
      }
      // Keep the confirmed result visible; closing does not submit a second request.
      setSaved(true)
      const resolution = historyResolutionFor(work.id)?.result
      if (!historyPendingFor(work.id) && (!resolution || !('state' in resolution) || resolution.state === 'succeeded')) {dialog.current?.close(); onClose(true); announce('已记下这次观看')}
    } catch {form.current?.querySelector<HTMLElement>('[role="alert"]')?.focus()}
  }
  const [saved, setSaved] = useState(false)
  useEffect(() => {
    if (mutation.ownedResolution && mutation.resolution && mutation.resolution !== initialResolution.current && !mutation.pending && !mutation.busy && mutation.resolution.local_result !== 'pending') {
      if (edit.mode === 'resume' && updateChapter && !('state' in mutation.resolution)) setProgressSaved(true)
      else setSaved(true)
    }
  }, [mutation.ownedResolution, mutation.resolution, mutation.pending, mutation.busy, edit.mode, updateChapter])
  const currentMissing = selectedRun && !availableRuns.some(run => run.id === selectedRun)
  return <dialog ref={dialog} className="resource-dialog history-dialog" aria-labelledby={titleId} onKeyDown={trapDialogFocus} onCancel={e => {e.preventDefault(); close()}}>
    <div className="dialog-heading"><div><h2 id={titleId}>{title}</h2><p className="muted">{work.title}</p></div><button type="button" className="icon-button" aria-label="关闭观看编辑器" disabled={mutation.busy} onClick={close}><Icon name="close" size={20} /></button></div>
    <form ref={form} onSubmit={e => {e.preventDefault(); void submit()}}>
      <fieldset disabled={locked || saved}>
        {edit.mode === 'action' && <p className="history-explanation">{edit.action === 'finish' ? '确认这次整部看完。无需逐集记录；保存实际完成经历，并将 Bangumi 改为看过。' : edit.action === 'rewatch' ? '确认开启新一轮，并将 Bangumi 改为在看。旧历史与已看集保留。' : edit.action === 'start' ? '确认实际开始观看，并将 Bangumi 改为在看。状态确认后开启本轮。' : edit.action === 'abandon' ? '结束这轮观看，并将 Bangumi 改为抛弃；不会算作看完一次。' : '记录本轮变化，并同步 Bangumi 条目状态。'}{edit.mode === 'action' && edit.run && <span> 本轮开始于 {timeLabel(edit.run.start_time)}。</span>}</p>}
        {edit.mode === 'record' && <label>记录内容<select value={kind} onChange={e => {const next = e.target.value as typeof kind; setKind(next); if (next === 'episode_completed') {setLoadChapters(true); setTime(nowTime())}}}><option value="work_completed">一次整部看完</option><option value="episode_completed">看完一集（含零散重看）</option></select></label>}
        {(edit.mode === 'record' || (edit.mode === 'edit' && edit.item.item_type === 'record')) && <>
          <details className="history-assignment"><summary>归入某次观看</summary><label>所属轮次<select value={selectedRun ?? ''} onChange={e => {setRunId(e.target.value || null)}}><option value="">独立记录（不归入整部观看）</option>{currentMissing && <option value={selectedRun ?? ''}>已选历史轮次</option>}{availableRuns.map(run => <option key={run.id} value={run.id}>{timeLabel(run.start_time)} · {run.state === 'active' ? '进行中' : run.state === 'paused' ? '已暂停' : '已结束'}</option>)}</select></label></details>
          {runPages.hasNextPage && <button type="button" className="text-button" disabled={runPages.isFetchingNextPage} onClick={() => {void runPages.fetchNextPage()}}>更多历史轮次</button>}
          {(watching.isError || runPages.isError) && <p role="alert">轮次读取失败，已有选择与草稿保留。<button type="button" className="text-button" onClick={() => {void watching.refetch(); void runPages.refetch()}}>重读轮次</button></p>}
        </>}
        {needsEpisode && <>
          <label>章节<select required value={episodeId} onChange={e => setEpisodeId(e.target.value)}><option value="">请选择实际章节</option>{[...known.values()].map(ep => <option key={ep.episode_id} value={ep.episode_id}>{episodeLabel(ep)}</option>)}</select></label>
          {!loadChapters && <button type="button" className="text-button" onClick={() => setLoadChapters(true)}>读取其他章节</button>}
          {episodes.isPending && loadChapters && <p role="status">正在读取章节…</p>}
          {(episodes.isError || episodes.data?.pages.some(p => p.stale)) && <p className="notice error" role="alert">章节刷新未完成；保留已核验章节与草稿。<button type="button" className="text-button" onClick={() => {void episodes.refetch()}}>重读章节</button></p>}
          {episodes.hasNextPage && <button type="button" className="text-button" disabled={episodes.isFetchingNextPage} onClick={() => {void episodes.fetchNextPage()}}>更多章节</button>}
          {selectedChapter && <p className="muted">Bangumi：{chapterLabel} · 本轮：{selectedChapter.run_completed ? '有完成记录' : '无完成记录'}；两者分别保留。</p>}
        </>}
        {edit.mode !== 'resume' && <WatchTimeField value={time} onChange={setTime} />}
        {edit.mode === 'run' && edit.run.state === 'ended' && <><h3>本轮结束时间</h3><WatchTimeField value={endTime} onChange={setEndTime} /><label>本轮结果<select value={result} onChange={e => setResult(e.target.value as typeof result)}><option value="unknown">结果待补充</option><option value="completed">实际看完</option><option value="abandoned">放弃</option></select></label></>}
        {edit.mode === 'record' && <p className="muted">补录只保存观看经历；整部补录不改变当前收藏状态。</p>}
        {edit.mode === 'record' && kind === 'episode_completed' && <label className="history-checkbox"><input type="checkbox" checked={syncEpisode} disabled={!episodes.data || episodes.data.pages.some(p => p.stale)} onChange={e => setSyncEpisode(e.target.checked)} />同时将这一集在 Bangumi 标为看过</label>}
        {edit.mode === 'resume' && <>
          <p className="muted">{selectedRun ? '更新本轮续看位置。' : '更新独立续看位置，不会开启新轮次。'}</p>
          <label>未看完的位置（分钟，可留空）<input type="number" min="0" max="1440" step="0.1" value={position} onChange={e => setPosition(e.target.value)} /></label>
          <p className="muted">留空表示已看到这集；填写表示这集尚未看完。不制造前面各集的观看日期。</p>
          <label className="history-checkbox"><input type="checkbox" checked={updateChapter} onChange={e => {setUpdateChapter(e.target.checked); setLoadChapters(true)}} />另行更新 Bangumi 章节状态</label>
          {updateChapter && <div className="history-chapter-picker"><label>章节目标状态<select value={chapterStatus} onChange={e => setChapterStatus(e.target.value as typeof chapterStatus)}><option value="completed">看过</option><option value="dropped">抛弃（跳过）</option><option value="wish">想看</option><option value="uncollected">未收藏</option></select></label><p className="muted">只更新明确勾选的章节，不按最大集号推断。最多选 100 集，不生成观看记录。</p>
          {chapters.map(ep => <label key={ep.episode_id} className="history-checkbox"><input type="checkbox" checked={selectedEpisodes.includes(ep.episode_id)} onChange={e => setSelectedEpisodes(rows => e.target.checked ? [...rows, ep.episode_id].slice(0, 100) : rows.filter(id => id !== ep.episode_id))} />{episodeLabel(ep)}</label>)}
          </div>}
        </>}
      </fieldset>
      {mutation.save.isError && <p className="notice error" tabIndex={-1} role="alert">{mutation.save.error.message} {progressSaved ? '续看位置已保存；章节状态尚未确认。' : '修改草稿已保留。'}{edit.mode === 'edit' || edit.mode === 'run' ? ' 若记录已在别处修改，请关闭后重新打开，再核对新内容。' : ''}</p>}
      {progressSaved && <p role="status">续看位置已保存。</p>}
      <HistoryFeedback mutation={mutation} episodes={[...known.values()]} quiet onRecovered={result => {if (result.local_result !== 'pending') {if (edit.mode === 'resume' && updateChapter) setProgressSaved(true); else setSaved(true)}}} />
      {!saved && !locked && <button type="button" className="text-button" onClick={() => {dialog.current?.close(); onClose(true)}}>还原草稿</button>}
      <div className="dialog-actions"><button type="button" className="button secondary" disabled={mutation.busy} onClick={close}>{saved ? '完成' : '关闭并保留草稿'}</button>{!saved && <button className="button primary" type="submit" disabled={locked || (syncEpisode && !episodes.data) || (updateChapter && (!selectedEpisodes.length || !episodes.data))}>{mutation.busy ? '保存中…' : edit.mode === 'edit' || edit.mode === 'run' ? '保存修正' : edit.mode === 'resume' ? '更新位置' : '记下这次观看'}</button>}</div>
    </form>
  </dialog>
}
