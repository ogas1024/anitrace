import { Button } from './ui/Button'
import { Checkbox } from './ui/Checkbox'
import { useEffect, useId, useRef, useState } from 'react'
import { historyPendingFor, historyResolutionFor } from '../api/history'
import type { Episode, Run, WatchTime } from '../api/historyTypes'
import type { WorkDetail } from '../api/types'
import { useHistoryMutation, HistoryFeedback } from './useHistoryMutation'
import { trapDialogFocus } from './dialogFocus'
import { nowTime, episodeLabel } from './historyPresentation'
import { WatchTimeField } from './WatchTimeField'
import { Icon } from './Icon'
import { useCollectionFeedback } from './CollectionFeedback'
import { EpisodeUndoPanel } from './EpisodeUndoPanel'

export type QuickWatch = {kind: 'episode'; episode: Episode; run: Run | null; episodeRevision: number; canSync: boolean; resumeRevision: number}
export function QuickWatchDialog({work, target, onClose}: {work: WorkDetail; target: QuickWatch; onClose: () => void}) {
  const id = useId(), dialog = useRef<HTMLDialogElement>(null)
  const mutation = useHistoryMutation(work.id), announce = useCollectionFeedback()
  const initialResolution = useRef(mutation.resolution)
  const [time, setTime] = useState<WatchTime>(nowTime)
  const [sync, setSync] = useState(target.canSync)
  const [saved, setSaved] = useState(false), [undo, setUndo] = useState(false)
  const done = target.episode.run_completed || (!target.run && target.episode.episode_status === 'completed')
  useEffect(() => {if (!undo && mutation.ownedResolution && mutation.resolution && mutation.resolution !== initialResolution.current && !mutation.busy && !mutation.pending && mutation.resolution.local_result !== 'pending') setSaved(true)}, [undo, mutation.ownedResolution, mutation.resolution, mutation.busy, mutation.pending])
  useEffect(() => {const previous = document.activeElement; dialog.current?.showModal(); return () => {if (previous instanceof HTMLElement && previous.isConnected) previous.focus()}}, [])
  function close() {if (!mutation.busy) {dialog.current?.close(); onClose()}}
  function finishUndo() {dialog.current?.close(); onClose()}
  async function submit(progress = false) {
    if (mutation.busy || mutation.pending || saved || (!progress && done)) return
    const root = `/works/${work.id}`
    const input = progress
      ? {path: `${root}/resume-point`, method: 'PUT', remote: sync, body: {run_id: target.run?.id ?? null, episode_id: target.episode.episode_id, position_seconds: null, expected_revision: target.resumeRevision, complete_through: true, sync_episode: sync, expected_episode_revision: target.episodeRevision}}
      : {path: `${root}/watch-records`, method: 'POST', remote: sync, body: {kind: 'episode_completed', episode_id: target.episode.episode_id, run_id: target.run?.id ?? null, watch_time: time, sync_episode: sync, ...(sync ? {expected_episode_revision: target.episodeRevision} : {})}}
    try {
      await mutation.save.mutateAsync(input)
      setSaved(true)
      const resolution = historyResolutionFor(work.id)?.result
      if (!historyPendingFor(work.id) && (!resolution || !('state' in resolution) || resolution.state === 'succeeded')) {
        announce(progress ? '已将这集及之前的集数标为看过' : '已记下这集')
        close()
      }
    } catch { /* The draft and recovery identity remain in the dialog. */ }
  }
  return <dialog ref={dialog} className="resource-dialog quick-watch-dialog" aria-labelledby={id} onKeyDown={trapDialogFocus} onCancel={e => {e.preventDefault(); close()}}>
    <header className="quick-watch-heading"><div><p>{work.title}</p><h2 id={id}>{undo ? `撤销 ${episodeLabel(target.episode)}` : episodeLabel(target.episode)}</h2></div><Button variant="ghost" size="icon" className="icon-button" aria-label="关闭观看操作" disabled={mutation.busy} onClick={close}><Icon name="close" size={19} /></Button></header>
    {undo ? <EpisodeUndoPanel workId={work.id} target={target} sync={sync} mutation={mutation} onClose={finishUndo} /> : <>
      {!saved && <fieldset disabled={mutation.busy || Boolean(mutation.pending)}>
        <div className="episode-quick-actions"><Button variant="default" className="button primary" disabled={done} onClick={() => {void submit()}}><Icon name="check" size={18} />{done ? '已看过' : '看完这集'}</Button><Button variant="secondary" className="button secondary" onClick={() => {void submit(true)}}><Icon name="bookmark" size={18} />已经看到这里</Button></div>
        <p className="quick-watch-description">“看到这里”会将{target.episode.episode_type === 0 ? '正篇' : '同类章节'}从第一集到这集标为看过，保留已有记录的日期。</p>
        {!done && <WatchTimeField disabled={mutation.busy || Boolean(mutation.pending)} value={time} onChange={setTime} />}
        <details className="quick-options"><summary>记录选项</summary><label className="history-checkbox"><Checkbox checked={sync} disabled={mutation.busy || Boolean(mutation.pending) || !target.canSync} onCheckedChange={setSync} />同步所标记集数的 Bangumi 已看状态</label><p>{target.run ? '记在这次观看里。' : '单独记录，不开启整部观看。'}集记录不影响整部刷数；“看到这里”补齐的日期未知。</p></details>
        {(target.episode.run_completed || target.episode.episode_status === 'completed') && <Button variant="link" className="text-button" onClick={() => setUndo(true)}>撤销已看</Button>}
      </fieldset>}
      {mutation.save.isError && <p className="notice error" role="alert">{mutation.save.error.message}</p>}
      <HistoryFeedback mutation={mutation} onRecovered={result => {if (result.local_result !== 'pending') setSaved(true)}} />
      {saved && <Button variant="secondary" className="button secondary" onClick={close}>知道了</Button>}
    </>}
  </dialog>
}
