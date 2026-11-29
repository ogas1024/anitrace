import { Button } from './ui/Button'
import { useRef, useState, useSyncExternalStore } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { historyPendingFor, subscribeHistoryPending } from '../api/history'
import { useMutation, useMutationState, useQuery, useQueryClient } from '@tanstack/react-query'
import type { CollectionStatus, WorkCard, WorkDetail, WorkPageResult } from '../api/types'
import { setDemoCollection } from '../api/demoLibrary'
import { clearPending, pendingFor, recoverPending, setCollection, subscribePending } from '../api/collections'
import type { Operation } from '../api/collections'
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
  const catalog = isDemoMode ? 'demo-catalog' : 'catalog'
  async function refresh(searchUpdated = false) {
    await Promise.all([
      cache.invalidateQueries({queryKey: searchUpdated ? [catalog, 'library'] : [catalog]}),
      ...['watching', 'viewings', 'episodes', 'work'].map(key => cache.invalidateQueries({queryKey: [key, work.id]})),
      ...['history-calendar', 'timeline', 'recommendations', 'integrations', 'demo-recommendations'].map(key => cache.invalidateQueries({queryKey: [key]})),
    ])
  }
  function confirmed(result: WorkCard) {
    const searchPages = {queryKey: [catalog, 'search'], predicate: (query: {state: {data: unknown}}) =>
      Boolean((query.state.data as WorkPageResult | undefined)?.items.some(item => item.id === result.id))}
    void cache.cancelQueries(searchPages)
    cache.setQueriesData<WorkPageResult>(searchPages, page => page && ({...page, items: page.items.map(item =>
      item.id === result.id && item.collection.revision <= result.collection.revision ? {...item, collection: result.collection} : item)}))
    cache.setQueryData<WorkDetail>(workKey(work.id), previous => previous && previous.collection.revision <= result.collection.revision
      ? {...previous, collection: result.collection} : previous)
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
    void refresh(true)
  }
  function showOperation(operation: Operation | null) {
    if (operation?.state === 'succeeded' && operation.work) confirmed(operation.work)
    if (operation?.state === 'failed') {
      setFailedFeedback(operation.error?.message ?? 'Bangumi 未确认目标状态。')
      void refresh()
    }
  }
  const recovery = useQuery({
    queryKey: ['collection-operation', work.id, unresolved?.requestKey], enabled: Boolean(unresolved) && !submitting,
    queryFn: async () => {
      if (!unresolved) return null
      const operation = await recoverPending(unresolved)
      showOperation(operation)
      return operation
    }, retry: false, refetchOnWindowFocus: false,
    refetchInterval: query => {
      const count = query.state.dataUpdateCount + query.state.errorUpdateCount
      return count < 25 ? (count < 4 ? 1000 : 5000) : false
    },
  })
  const check = useMutation({
    mutationFn: async () => {
      if (!unresolved) return
      const result = await recoverPending(unresolved, true)
      if (result) showOperation(result)
      else {
        await getWork(work.id)
        if (pendingFor(work.id)?.requestKey !== unresolved.requestKey) return
        clearPending(work.id)
        setFailedFeedback('未找到上次请求，已刷新收藏状态。请核对后重新选择。')
        void refresh()
      }
    }, retry: false,
  })
  const save = useMutation({mutationKey,
    mutationFn: async (input: {work: WorkCard; status: CollectionStatus}) => isDemoMode
      ? {work: await setDemoCollection(input.work.id, input.status, input.work.collection.revision), operation_id: 'demo'}
      : setCollection(input.work, input.status),
    retry: false,
    onSuccess: result => {
      if (result && 'operation_id' in result) confirmed(result.work)
      else showOperation(result)
    },
    onError: error => { announce(error.message); void refresh() },
  })
  const current = work.collection.status
  const next: CollectionStatus | null = current === 'wish' ? 'watching' : current === 'watching' ? 'completed' : current === null ? 'wish' : null
  const quickLabel = current === 'wish' ? '开始看' : current === 'watching' ? '标记看过' : '加入想看'
  function change(status: CollectionStatus) {
    if (!pending && baseline && status !== current) {
      setFeedback(''); setFailedFeedback(''); check.reset()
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
    {compact && current !== null && submitting && <p className="collection-pending" role="status">正在保存收藏状态…</p>}
    {unresolved && !submitting && <div className="collection-pending" role="status">
      <span>{check.error?.message ?? recovery.error?.message ?? `${unresolved.target ? `「${collectionLabels[unresolved.target]}」` : '收藏修改'}待确认，可继续浏览。`}</span>
      <Button variant="link" className="text-button" disabled={check.isPending} onClick={() => check.mutate()}>{check.isPending ? '核对中…' : '核对这部作品'}</Button>
    </div>}
    {!unresolved && (save.isError || failedFeedback) && <div className="collection-error" role="alert"><span>{save.error?.message ?? failedFeedback}</span>
      <Button variant="link" className="text-button" onClick={async () => {await refresh(); save.reset(); setFailedFeedback('')}}>刷新状态</Button></div>}
    {!compact && <p className="collection-feedback" role="status">{feedback || (submitting ? '正在向 Bangumi 确认…' : !baseline ? '请先在设置完成收藏同步。' : isDemoMode ? '仅修改本地示范，不同步到 Bangumi。' : '')}</p>}
    {confirmation && <StateConfirmation returnFocus={confirmation.returnFocus} work={confirmation.work} status={confirmation.status} busy={submitting} onClose={() => {if (!submitting) setConfirmation(null)}} onConfirm={() => {
      if (pending) return
      save.mutate({work: confirmation.work, status: confirmation.status})
      setConfirmation(null)
    }} />}
  </div>
}
