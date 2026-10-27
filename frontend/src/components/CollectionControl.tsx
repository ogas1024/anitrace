import { Button } from './ui/Button'
import { useRef, useState, useSyncExternalStore } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { historyPendingFor, subscribeHistoryPending } from '../api/history'
import { useMutation, useMutationState, useQuery, useQueryClient } from '@tanstack/react-query'
import type { CollectionStatus, WorkCard, WorkDetail } from '../api/types'
import { setDemoCollection } from '../api/demoLibrary'
import { clearPending, pendingFor, recoverPending, setCollection, subscribePending, syncBangumi } from '../api/collections'
import { integrationsQuery } from '../api/integrations'
import { isDemoMode } from '../api/mode'
import { getWork, workKey } from '../api/works'
import { collectionLabels } from './libraryPresentation'
import { Icon } from './Icon'
import { useCollectionFeedback } from './CollectionFeedback'
import { Select } from './ui/Select'
import { collectionOptions } from './ui/collectionOptions'
import { StateConfirmation } from './StateConfirmation'

export function CollectionControl({work, compact = false, hideQuick = false}: {work: WorkCard; compact?: boolean; hideQuick?: boolean}) {
  const cache = useQueryClient()
  const location = useLocation()
  const historyPending = useSyncExternalStore(subscribeHistoryPending, () => historyPendingFor(work.id))
  const historyBusy = useMutationState({filters: {mutationKey: ['history-write', work.id], status: 'pending'}}).length > 0
  const announce = useCollectionFeedback()
  const [feedback, setFeedback] = useState('')
  const [failedFeedback, setFailedFeedback] = useState('')
  const [confirmation, setConfirmation] = useState<{work: WorkCard; status: CollectionStatus; returnFocus: HTMLElement | null} | null>(null)
  const control = useRef<HTMLDivElement>(null)
  const connections = useQuery({...integrationsQuery, enabled: !isDemoMode, staleTime: 30_000})
  const connection = connections.data?.find(item => item.provider === 'bangumi')
  const baseline = isDemoMode || Boolean(connection?.configured && connection.last_success_at && !['SYNC_REQUIRED', 'IDENTITY_CHANGED', 'PROVIDER_AUTH_FAILED'].includes(connection.error_code ?? ''))
  const unresolved = useSyncExternalStore(subscribePending, () => pendingFor(work.id))
  const mutationKey = ['collection-write', work.id]
  const submitting = useMutationState({filters: {mutationKey, status: 'pending'}}).length > 0
  const pending = submitting || Boolean(unresolved) || (!isDemoMode && (Boolean(historyPending) || historyBusy))
  async function refresh() {
    await Promise.all(['timeline', 'watching', 'viewings', 'episodes', 'work', 'catalog', 'recommendations', 'integrations', 'demo-catalog', 'demo-recommendations'].map(key => cache.invalidateQueries({queryKey: [key]})))
  }
  function confirmed(result: WorkCard) {
    cache.setQueryData<WorkDetail>(workKey(work.id), previous => previous ? {...previous, ...result} : previous)
    const label = result.collection.status ? collectionLabels[result.collection.status] : '未收藏'
    const message = `《${result.title}》已标记${label}${isDemoMode ? ' · 本地示范' : ''}`
    setFeedback(message); announce(message)
    // Moving a card out of the current category must leave keyboard focus useful.
    if (compact && window.location.pathname === `/library/${work.collection.status}` && result.collection.status !== work.collection.status) {
      const article = control.current?.closest('.poster-card')
      const next = article?.nextElementSibling?.querySelector<HTMLElement>('a')
      if (next) next.focus()
      else document.querySelector<HTMLElement>('.library-heading h1')?.focus()
    }
    void refresh()
  }
  const recovery = useQuery({
    queryKey: ['collection-operation', work.id, unresolved?.requestKey], enabled: Boolean(unresolved) && !submitting,
    queryFn: async () => {
      if (!unresolved) return null
      const operation = await recoverPending(unresolved)
      if (operation?.state === 'succeeded' && operation.work) confirmed(operation.work)
      else if (operation?.state === 'failed') { setFailedFeedback(operation.error?.message ?? '目标状态未确认，请刷新。'); void refresh() }
      return operation
    }, retry: false, refetchOnWindowFocus: false,
    refetchInterval: query => query.state.dataUpdateCount + query.state.errorUpdateCount < 3 ? 5000 : false,
  })
  const save = useMutation({mutationKey,
    mutationFn: async (input: {work: WorkCard; status: CollectionStatus}) => isDemoMode
      ? {work: await setDemoCollection(input.work.id, input.status, input.work.collection.revision), operation_id: 'demo'}
      : setCollection(input.work, input.status),
    retry: false,
    onSuccess: result => {
      if (result && 'operation_id' in result) confirmed(result.work)
      else if (result?.state === 'succeeded' && result.work) confirmed(result.work)
      else if (result?.state === 'failed') setFailedFeedback(result.error?.message ?? '修改未确认，请刷新。')
      else setFeedback('正在确认，请稍后刷新；不会重复发送修改。')
    },
    onError: error => { announce(error.message); void refresh() },
  })
  const current = work.collection.status
  const next: CollectionStatus | null = current === 'wish' ? 'watching' : current === 'watching' ? 'completed' : current === null ? 'wish' : null
  const quickLabel = current === 'wish' ? '开始看' : current === 'watching' ? '标记看过' : '加入想看'
  function change(status: CollectionStatus) {
    if (!pending && baseline && status !== current) {
      setFeedback(''); setFailedFeedback('')
      if (!isDemoMode && (status === 'watching' || status === 'completed')) {
        const active = document.activeElement
        const returnFocus = active instanceof HTMLElement && control.current?.contains(active)
          ? active : control.current?.querySelector<HTMLElement>('[role="combobox"]') ?? null
        setConfirmation({work, status, returnFocus})
      }
      else save.mutate({work, status})
    }
  }
  return <div ref={control} className={`collection-control ${compact ? 'compact' : ''}`}>
    <div className="collection-buttons">
      {!isDemoMode && compact && current !== null && <Link className="collection-quick" to={`/subjects/${work.id}#watching`} state={{from: location.pathname + location.search}}>记录观看</Link>}
      {!hideQuick && next && (!compact || isDemoMode || current === null) && <Button variant={compact ? 'link' : 'default'} className={compact ? 'collection-quick' : 'button primary'} disabled={pending || !baseline} onClick={() => change(next)} aria-label={`《${work.title}》${quickLabel}`}>
        <Icon name={next === 'completed' ? 'check' : next === 'watching' ? 'watching' : 'bookmark'} size={compact ? 14 : 18} />{submitting ? '保存中…' : unresolved ? '正在确认' : quickLabel}
      </Button>}
      <div className="collection-picker" title={baseline ? '更改观看状态' : '请先在设置完成收藏同步'}>
        <span className="sr-only">《{work.title}》观看状态</span>
        <Select aria-label={`《${work.title}》观看状态`} value={current ?? ''} disabled={pending || !baseline}
          className={compact ? 'ui-select-quiet' : 'ui-select-status'}
          onValueChange={value => change(value as CollectionStatus)}
          options={current ? collectionOptions : [{value: '', label: '未收藏', disabled: true}, ...collectionOptions]} />
      </div>
    </div>
    {(save.isError || unresolved || recovery.isError || failedFeedback) && <div className="collection-error" role="alert"><span>{unresolved ? '正在确认；请稍后刷新。' : save.error?.message ?? recovery.error?.message ?? failedFeedback}</span><Button variant="link" className="text-button" onClick={async () => {
      if (unresolved) {
        try {
          const result = await recoverPending(unresolved)
          if (!result) {
            await getWork(work.id)
            clearPending(work.id)
            setFeedback('未找到请求记录，已刷新状态；请确认后重新选择。')
          } else if (result.state === 'succeeded' && result.work) confirmed(result.work)
          else if (result.state === 'failed') setFailedFeedback(result.error?.message ?? '修改未确认。')
          else { await syncBangumi(); void recovery.refetch(); setFeedback('正在只读刷新并确认，请稍后查看。') }
        } catch (error) { setFeedback(error instanceof Error ? error.message : '暂时无法确认。') }
      }
      await refresh(); save.reset(); setFailedFeedback('')
    }}>刷新状态</Button></div>}
    {!compact && <p className="collection-feedback" role="status">{feedback || (submitting ? '正在向 Bangumi 确认…' : !baseline ? '请先在设置完成收藏同步。' : isDemoMode ? '仅修改本地示范，不同步到 Bangumi。' : '')}</p>}
    {confirmation && <StateConfirmation returnFocus={confirmation.returnFocus} work={confirmation.work} status={confirmation.status} busy={submitting} onClose={() => {if (!submitting) setConfirmation(null)}} onConfirm={() => {if (!pending) void save.mutateAsync({work: confirmation.work, status: confirmation.status}).then(() => setConfirmation(null)).catch(() => setConfirmation(null))}} />}
  </div>
}
