import { DisclosureSummary } from './ui/DisclosureSummary'
import { Button } from './ui/Button'
import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { useMutation, useMutationState, useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError } from '../api/client'
import { historyPendingFor, historyResolutionFor, historyRequest, recoverHistory, subscribeHistoryPending } from '../api/history'
import { syncBangumi } from '../api/collections'
import { episodeLabel } from './historyPresentation'
import { Icon } from './Icon'
import type { EpisodeIdentity, HistoryOperation, HistoryResult } from '../api/historyTypes'

export function historyMessage(result: HistoryResult | HistoryOperation) {
  const local = result.local_result === 'saved' ? '本地观看记录已保存' : result.local_result === 'unchanged' ? ('kind' in result && result.kind === 'episode_write' ? '此次章节修改不新增观看经历' : '本地记录未重复新增') : '本地观看动作尚待确认'
  if ('state' in result) {
    const remote = result.state === 'succeeded' ? 'Bangumi 已确认' : result.state === 'failed' ? `Bangumi 未同步：${result.error?.message.replace(/[。.!]+$/, '') ?? '目标状态未确认'}` : 'Bangumi 结果待确认；不会重复发送'
    const chapters = result.episode_results.length ? `章节结果：${Object.entries(result.episode_results.reduce<Record<string, number>>((counts, ep) => {const label = {confirmed: '已确认', unchanged: '无需修改', failed: '失败', uncertain: '待确认'}[ep.state]; counts[label] = (counts[label] ?? 0) + 1; return counts}, {})).map(([label, count]) => `${label} ${count} 集`).join('，')}。` : ''
    return `${local}。${remote}。${chapters}`
  }
  if (result.remote_error) return `${local}。Bangumi 未同步（${result.remote_error}）；请勿重复记一遍。`
  if (result.operation_id || result.remote_operation_id) return `${local}。Bangumi 结果待确认。`
  return `${local}；本次没有修改 Bangumi。`
}
export function useHistoryMutation(workId: string) {
  const cache = useQueryClient()
  const [feedback, setFeedback] = useState('')
  const resolutionState = useSyncExternalStore(subscribeHistoryPending, () => historyResolutionFor(workId))
  const resolution = resolutionState?.result
  const ownKey = useRef<string | null>(null)
  const initialResolution = useRef(resolution)
  const pending = useSyncExternalStore(subscribeHistoryPending, () => historyPendingFor(workId))
  const mutationKey = ['history-write', workId]
  const busy = useMutationState({filters: {mutationKey, status: 'pending'}}).length > 0
  async function refresh() {
    // Keep actionable chapter revisions and the current run in step with the
    // receipt. Reading the library and timeline must not hold the panel open.
    for (const key of ['history-calendar', 'timeline', 'catalog', 'recommendations', 'integrations']) {
      void cache.invalidateQueries({queryKey: [key]})
    }
    for (const key of ['viewings', 'work']) {
      void cache.invalidateQueries({queryKey: [key, workId]})
    }
    await Promise.all(['episodes', 'watching'].map(key => cache.invalidateQueries({queryKey: [key, workId]})))
  }
  async function recover() {
    const current = historyPendingFor(workId)
    if (!current) return
    ownKey.current = current.key
    const result = await recoverHistory(current)
    setFeedback(historyMessage(result))
    return result
  }
  const recovery = useQuery({
    queryKey: ['history-recovery', workId, pending?.key],
    enabled: Boolean(pending?.remote) && !busy,
    queryFn: async () => {
      const result = await recover()
      if (result) await refresh()
      return result ?? null
    },
    retry: false, refetchOnWindowFocus: false,
    refetchInterval: query => query.state.dataUpdateCount + query.state.errorUpdateCount < 3 ? 5000 : false,
  })
  const save = useMutation({mutationKey, retry: false,
    mutationFn: async (input: {path: string; method: string; body: object; remote?: boolean}) => {
      setFeedback('')
      try {
        const request = historyRequest(workId, input.path, input.method, input.body, input.remote)
        ownKey.current = historyPendingFor(workId)?.key ?? null
        const result = await request
        setFeedback(historyMessage(result))
        if (historyPendingFor(workId)?.remote) {
          try {await recover()} catch { /* Persisted identity remains recoverable with GET. */ }
        }
      } catch (error) {
        if (error instanceof ApiError && error.operationId) {
          try {const result = await recover(); if (result?.local_result === 'saved') return} catch { /* Keep draft and pending identity. */ }
        }
        throw error
      } finally {await refresh()}
    },
    onError: error => setFeedback(`${error.message}${historyPendingFor(workId) ? ' 请先确认上次结果，草稿仍保留。' : ''}`),
  })
  useEffect(() => {if (recovery.error) setFeedback(`${recovery.error.message} 上次结果尚未确认，未重复发送。`)}, [recovery.error])
  useEffect(() => {if (resolution && resolution !== initialResolution.current) setFeedback(historyMessage(resolution))}, [resolution])
  return {save, feedback, resolution, ownedResolution: resolutionState?.key === ownKey.current, result: resolution ?? recovery.data, busy, pending, refresh,
    confirm: async (sync = false) => {
      try {if (sync) await syncBangumi(); const result = await recover(); await refresh(); return result} catch (error) {setFeedback(error instanceof Error ? error.message : '尚未确认，请稍后重试。')}
    }}
}
export type HistoryMutation = ReturnType<typeof useHistoryMutation>
export function HistoryFeedback({mutation, episodes = [], quiet = false, onRecovered}: {mutation: HistoryMutation; episodes?: EpisodeIdentity[]; quiet?: boolean; onRecovered?: (result: HistoryOperation | HistoryResult) => void}) {
  const results = (mutation.ownedResolution || mutation.pending || mutation.busy) && mutation.result && 'episode_results' in mutation.result ? mutation.result.episode_results : []
  if (quiet && !mutation.pending && !mutation.busy && !mutation.save.isError && (!mutation.result || !('state' in mutation.result) || mutation.result.state === 'succeeded')) return null
  return <div className="history-feedback" aria-live="polite">
    {(mutation.feedback || mutation.pending || mutation.busy) && <p role="status">{mutation.busy && <Icon name="loading" className="history-spinner" size={16} />}{mutation.busy ? '正在保存，请稍候…' : mutation.feedback || '上次结果尚待确认。'}</p>}
    {results.length > 0 && <details className="history-episode-results"><DisclosureSummary>查看章节同步明细</DisclosureSummary><ul>{results.map(result => {const episode = episodes.find(ep => ep.episode_id === result.episode_id); return <li key={result.episode_id}>{episode ? episodeLabel(episode) : '已选章节（资料暂缺）'} · {{confirmed: '已确认', unchanged: '无需修改', failed: '同步失败', uncertain: '结果待确认'}[result.state]}</li>})}</ul></details>}
    {mutation.pending && !mutation.busy && <div className="history-actions">
      <Button type="button" variant="link" className="text-button" onClick={async () => {const result = await mutation.confirm(); if (result) onRecovered?.(result)}}>{mutation.pending.remote ? '只读确认结果' : '确认本地保存（同一请求）'}</Button>
      {mutation.pending.remote && <Button type="button" variant="link" className="text-button" onClick={async () => {const result = await mutation.confirm(true); if (result) onRecovered?.(result)}}>刷新 Bangumi 并确认</Button>}
    </div>}
  </div>
}
