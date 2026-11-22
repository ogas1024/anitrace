import { DisclosureSummary } from './ui/DisclosureSummary'
import { Button } from './ui/Button'
import { Checkbox } from './ui/Checkbox'
import { useEffect, useId, useRef, useState } from 'react'
import { historyPendingFor } from '../api/history'
import type { Episode, Run, WatchTime } from '../api/historyTypes'
import type { WorkDetail } from '../api/types'
import { useHistoryMutation, HistoryFeedback } from './useHistoryMutation'
import { AnchoredPanel } from './ui/Popover'
import { nowTime, episodeLabel } from './historyPresentation'
import { WatchTimeField } from './WatchTimeField'
import { Icon } from './Icon'
import { useCollectionFeedback } from './CollectionFeedback'
import { EpisodeUndoPanel } from './EpisodeUndoPanel'

export type QuickWatch = {kind: 'episode'; anchor: HTMLElement; episode: Episode; run: Run | null; episodeRevision: number; canSync: boolean; resumeRevision: number}
export function QuickWatchDialog({work, target, onClose}: {work: WorkDetail; target: QuickWatch; onClose: () => void}) {
  const id = useId(), submitting = useRef(false), finished = useRef(false)
  const mutation = useHistoryMutation(work.id), announce = useCollectionFeedback()
  const [open, setOpen] = useState(true)
  const [time, setTime] = useState<WatchTime>(nowTime)
  const [sync, setSync] = useState(target.canSync)
  const [saved, setSaved] = useState(false), [undo, setUndo] = useState(false)
  const [action, setAction] = useState<'episode' | 'progress'>('episode')
  const done = target.episode.run_completed || (!target.run && target.episode.episode_status === 'completed')
  useEffect(() => {
    if (undo || !mutation.ownedResolution || !mutation.resolution || mutation.busy) return
    const result = mutation.resolution
    if (result.local_result === 'saved' || result.local_result === 'unchanged') setSaved(true)
    // Only a settled result belonging to this panel can close it, including recovery.
    if (mutation.pending || finished.current || result.local_result === 'pending' || result.local_result === null) return
    if ('state' in result ? result.state !== 'succeeded' : result.remote_error || result.operation_id || result.remote_operation_id) return
    finished.current = true
    announce(action === 'progress' ? '已按所选时间补齐观看记录，已有日期保留' : '已记下这集')
    setOpen(false)
  }, [undo, mutation.ownedResolution, mutation.resolution, mutation.busy, mutation.pending, action, announce])
  function close() {if (!mutation.busy) setOpen(false)}
  function finishUndo() {setOpen(false)}
  async function submit(progress = false) {
    if (submitting.current || mutation.busy || historyPendingFor(work.id) || saved || (!progress && done)) return
    submitting.current = true
    setAction(progress ? 'progress' : 'episode')
    const root = `/works/${work.id}`
    const input = progress
      ? {path: `${root}/resume-point`, method: 'PUT', remote: sync, body: {run_id: target.run?.id ?? null, episode_id: target.episode.episode_id, watch_time: time, position_seconds: null, expected_revision: target.resumeRevision, complete_through: true, sync_episode: sync, expected_episode_revision: target.episodeRevision}}
      : {path: `${root}/watch-records`, method: 'POST', remote: sync, body: {kind: 'episode_completed', episode_id: target.episode.episode_id, run_id: target.run?.id ?? null, watch_time: time, sync_episode: sync, ...(sync ? {expected_episode_revision: target.episodeRevision} : {})}}
    try {
      await mutation.save.mutateAsync(input)
    } catch { /* Keep the draft and durable recovery identity in the panel. */ }
    finally {submitting.current = false}
  }
  return <AnchoredPanel anchor={target.anchor} busy={mutation.busy} labelledBy={id} open={open} setOpen={setOpen} onClose={onClose}>
    <header className="quick-watch-heading"><h2 id={id} title={episodeLabel(target.episode)}>{undo ? `撤销 ${episodeLabel(target.episode)}` : episodeLabel(target.episode)}</h2><Button variant="ghost" size="icon" className="icon-button" aria-label="关闭观看操作" disabled={mutation.busy} onClick={close}><Icon name="close" size={19} /></Button></header>
    {undo ? <EpisodeUndoPanel workId={work.id} target={target} sync={sync} mutation={mutation} onClose={finishUndo} /> : <>
      {!saved && <fieldset disabled={mutation.busy || Boolean(mutation.pending)} aria-busy={mutation.busy}>
        <div className="episode-quick-actions"><Button variant="menu" disabled={done} onClick={() => {void submit()}}><Icon name={mutation.busy && action === 'episode' ? 'loading' : 'check'} className={mutation.busy && action === 'episode' ? 'history-spinner' : undefined} size={18} />{mutation.busy && action === 'episode' ? '正在记录…' : done ? '已看过' : '看完这集'}</Button><Button variant="menu" onClick={() => {void submit(true)}}><Icon name={mutation.busy && action === 'progress' ? 'loading' : 'bookmark'} className={mutation.busy && action === 'progress' ? 'history-spinner' : undefined} size={18} />{mutation.busy && action === 'progress' ? '正在标记…' : '已经看到这里'}</Button></div>
        <details className="quick-options"><DisclosureSummary><span>记录选项</span></DisclosureSummary>
          <WatchTimeField disabled={mutation.busy || Boolean(mutation.pending)} value={time} onChange={setTime} />
          <label className="history-checkbox"><Checkbox checked={sync} disabled={mutation.busy || Boolean(mutation.pending) || !target.canSync} onCheckedChange={setSync} />同步所标记集数的 Bangumi 已看状态</label>
          <p>“看到这里”将本集及之前漏记的{target.episode.episode_type === 0 ? '正篇' : '同类章节'}统一记为所选时间；已有明确日期保留。</p>
          <p>{target.run ? '记在这次观看里。' : '单独记录，不开启整部观看。'}集记录不影响整部刷数。</p>
        </details>
        {(target.episode.run_completed || target.episode.episode_status === 'completed') && <Button variant="link" className="text-button" onClick={() => setUndo(true)}>撤销已看</Button>}
      </fieldset>}
      {mutation.save.isError && <p className="notice error" role="alert">{mutation.save.error.message}</p>}
      <HistoryFeedback mutation={mutation} episodes={[target.episode]} />
      {saved && <Button variant="secondary" className="button secondary" onClick={close}>知道了</Button>}
    </>}
    {mutation.busy && <p className="quick-watch-busy-hint">正在处理，完成后即可关闭；请勿重复提交。</p>}
  </AnchoredPanel>
}
