import { useEffect, useId, useRef, useState } from 'react'
import { historyPendingFor, historyResolutionFor } from '../api/history'
import type { Episode, Run, WatchAction, WatchTime } from '../api/historyTypes'
import type { WorkDetail } from '../api/types'
import { useHistoryMutation, HistoryFeedback } from './useHistoryMutation'
import { trapDialogFocus } from './dialogFocus'
import { nowTime, todayTime, episodeLabel } from './historyPresentation'
import { WatchTimeField } from './WatchTimeField'
import { Icon } from './Icon'
import { useCollectionFeedback } from './CollectionFeedback'

export type QuickWatch = {kind: 'action'; action: WatchAction; run: Run | null} | {kind: 'episode'; episode: Episode; run: Run | null; episodeRevision: number; canSync: boolean; resumeRevision: number}
const titles: Record<WatchAction, string> = {start: '开始这次观看', rewatch: '再看一次', finish: '这次看完了', pause: '暂时搁置', resume: '继续这次观看', abandon: '结束这次观看'}
export function QuickWatchDialog({work, target, onClose}: {work: WorkDetail; target: QuickWatch; onClose: () => void}) {
  const initialWork = useRef(work).current
  const id = useId(), dialog = useRef<HTMLDialogElement>(null)
  const mutation = useHistoryMutation(work.id), announce = useCollectionFeedback()
  const initialResolution = useRef(mutation.resolution)
  const [time, setTime] = useState<WatchTime>(() => target.kind === 'action' && target.action === 'finish' ? todayTime() : nowTime())
  const [sync, setSync] = useState(target.kind === 'episode' && target.canSync)
  const [saved, setSaved] = useState(false)
  useEffect(() => {if (mutation.ownedResolution && mutation.resolution && mutation.resolution !== initialResolution.current && !mutation.busy && !mutation.pending && mutation.resolution.local_result !== 'pending') setSaved(true)}, [mutation.ownedResolution, mutation.resolution, mutation.busy, mutation.pending])
  const title = target.kind === 'action' ? titles[target.action] : episodeLabel(target.episode)
  useEffect(() => {const previous = document.activeElement; dialog.current?.showModal(); return () => {if (previous instanceof HTMLElement && previous.isConnected) previous.focus()}}, [])
  function close() {if (!mutation.busy) {dialog.current?.close(); onClose()}}
  async function submit(progress = false) {
    if (mutation.busy || mutation.pending || saved) return
    const root = `/works/${work.id}`
    const input = target.kind === 'action'
      ? {path: `${root}/watch-actions`, method: 'POST', remote: true, body: {action: target.action, watch_time: time, expected_collection_revision: initialWork.collection.revision, run_id: target.run?.id ?? null, expected_revision: target.run?.revision ?? null}}
      : progress
      ? {path: `${root}/resume-point`, method: 'PUT', remote: sync, body: {run_id: target.run?.id ?? null, episode_id: target.episode.episode_id, position_seconds: null, expected_revision: target.resumeRevision, complete_through: true, sync_episode: sync, expected_episode_revision: target.episodeRevision}}
      : {path: `${root}/watch-records`, method: 'POST', remote: sync, body: {kind: 'episode_completed', episode_id: target.episode.episode_id, run_id: target.run?.id ?? null, watch_time: time, sync_episode: sync, ...(sync ? {expected_episode_revision: target.episodeRevision} : {})}}
    try {
      await mutation.save.mutateAsync(input)
      setSaved(true)
      const resolution = historyResolutionFor(work.id)?.result
      if (!historyPendingFor(work.id) && (!resolution || !('state' in resolution) || resolution.state === 'succeeded')) {
        announce(progress ? '已将这集及之前的集数标为看过' : target.kind === 'episode' ? '已记下这集' : `${titles[target.action]}，已记录`)
        close()
      }
    } catch { /* The draft and recovery identity remain in the dialog. */ }
  }
  return <dialog ref={dialog} className="resource-dialog quick-watch-dialog" aria-labelledby={id} onKeyDown={trapDialogFocus} onCancel={e => {e.preventDefault(); close()}}>
    <header className="quick-watch-heading"><div><p>{work.title}</p><h2 id={id}>{title}</h2></div><button className="icon-button" aria-label="关闭观看操作" disabled={mutation.busy} onClick={close}><Icon name="close" size={19} /></button></header>
    {target.kind === 'action' && <p className="quick-watch-description">{target.action === 'rewatch' ? '开启新一轮，保留之前的观看经历。' : target.action === 'finish' ? '确认整部看完了。中间没记集数也没关系。' : target.action === 'start' ? '从这里记下这次观看的开始。' : target.action === 'abandon' ? '结束这一轮，之前的记录会保留。' : target.action === 'pause' ? '这一轮先放一放，之后可以接着看。' : '接着上次的这一轮继续。'}</p>}
    {!saved && <fieldset disabled={mutation.busy || Boolean(mutation.pending)}>
      {target.kind === 'episode' && <div className="episode-quick-actions"><button className="button primary" onClick={() => {void submit()}}><Icon name="check" size={18} />{target.episode.run_completed ? '再看一次这集' : '看完这集'}</button><button className="button secondary" onClick={() => {void submit(true)}}><Icon name="bookmark" size={18} />已经看到这里</button></div>}
      {target.kind === 'episode' && <p className="quick-watch-description">“看到这里”会将{target.episode.episode_type === 0 ? '正篇' : '同类章节'}从第一集到这集标为看过，保留已有记录的日期。</p>}
      <WatchTimeField value={time} onChange={setTime} />
      {target.kind === 'episode' && <details className="quick-options"><summary>记录选项</summary><label className="history-checkbox"><input type="checkbox" checked={sync} disabled={!target.canSync} onChange={e => setSync(e.target.checked)} />同步所标记集数的 Bangumi 已看状态</label><p>{target.run ? '记在这次观看里。' : '单独记录，不开启整部重看。'}“看完这集”使用所选日期；“看到这里”补齐的集数日期未知，不影响之后的集数。</p></details>}
      {target.kind === 'action' && <button className="button primary quick-watch-confirm" onClick={() => {void submit()}}>{target.action === 'finish' ? '确认看完' : target.action === 'rewatch' || target.action === 'start' ? '确认开始' : '确认'}<Icon name="check" size={17} /></button>}
    </fieldset>}
    {mutation.save.isError && <p className="notice error" role="alert">{mutation.save.error.message}</p>}
    <HistoryFeedback mutation={mutation} onRecovered={result => {if (result.local_result !== 'pending') setSaved(true)}} />
    {saved && <button className="button secondary" onClick={close}>知道了</button>}
  </dialog>
}
