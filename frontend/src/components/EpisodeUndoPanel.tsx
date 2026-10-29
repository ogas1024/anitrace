import { Button } from './ui/Button'
import { useRef, useState } from 'react'
import { historyResolutionFor } from '../api/history'
import type { QuickWatch } from './QuickWatchDialog'
import { HistoryFeedback, type HistoryMutation } from './useHistoryMutation'
import { useCollectionFeedback } from './CollectionFeedback'

export function EpisodeUndoPanel({workId, target, sync, mutation, onClose}: {workId: string; target: QuickWatch; sync: boolean; mutation: HistoryMutation; onClose: () => void}) {
  const [localSaved, setLocalSaved] = useState(false), [remoteAttempted, setRemoteAttempted] = useState(false)
  const announce = useCollectionFeedback()
  const phase = useRef<'local' | 'remote'>('local')
  const remote = sync && target.canSync && target.episode.episode_status === 'completed'
  const locked = mutation.busy || Boolean(mutation.pending)
  async function submit() {
    if (locked || remoteAttempted) return
    const root = `/works/${workId}`
    try {
      if (!localSaved) {
        phase.current = 'local'
        await mutation.save.mutateAsync({path: `${root}/episode-undo`, method: 'POST', body: {
          run_id: target.run?.id ?? null, episode_id: target.episode.episode_id, records: target.episode.completed_records ?? [],
        }})
        setLocalSaved(true)
      }
      if (remote) {
        phase.current = 'remote'; setRemoteAttempted(true)
        await mutation.save.mutateAsync({path: `${root}/episode-collection`, method: 'PUT', remote: true,
          body: {episode_ids: [target.episode.episode_id], status: 'uncollected', expected_episode_revision: target.episodeRevision}})
        const result = historyResolutionFor(workId)?.result
        if (!result || !('state' in result) || result.state !== 'succeeded') return
      }
      announce('已撤销这集的已看记录')
      onClose()
    } catch { /* Each phase retains its own permanent key and result. */ }
  }
  return <div className="episode-undo-panel">
    <p className="quick-watch-description">撤销{target.run ? '这集在本轮的记录' : '这集的独立记录'}，其他轮次保留。{remote ? '同时取消 Bangumi 上这集的已看状态。' : '这次只修改本地记录。'}整部状态与刷数保持不变。</p>
    {localSaved && <p role="status">本地集记录已撤销。</p>}
    {mutation.save.isError && <p className="notice error" role="alert">{mutation.save.error.message}</p>}
    <HistoryFeedback mutation={mutation} onRecovered={() => {if (phase.current === 'local') setLocalSaved(true)}} />
    <div className="dialog-actions"><Button variant="secondary" className="button secondary" disabled={mutation.busy} onClick={onClose}>{localSaved ? '完成' : '取消'}</Button>{!remoteAttempted && <Button variant="default" className="button primary" disabled={locked} onClick={() => {void submit()}}>{mutation.busy ? '正在撤销…' : localSaved && remote ? '同步取消已看' : '确认撤销'}</Button>}</div>
  </div>
}
