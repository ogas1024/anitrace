import { useState } from 'react'
import { useMutation, useMutationState, useQueryClient } from '@tanstack/react-query'
import type { CollectionStatus, WorkCard } from '../api/types'
import { setDemoCollection } from '../api/demoLibrary'
import { workKey } from '../api/works'
import { collectionLabels } from './libraryPresentation'
import { Icon } from './Icon'
import { useCollectionFeedback } from './CollectionFeedback'

export function CollectionControl({work, compact = false}: {work: WorkCard; compact?: boolean}) {
  const cache = useQueryClient()
  const announce = useCollectionFeedback()
  const [feedback, setFeedback] = useState('')
  const mutationKey = ['demo-collection-write', work.id]
  const pending = useMutationState({filters: {mutationKey, status: 'pending'}}).length > 0
  const save = useMutation({mutationKey,
    mutationFn: (status: CollectionStatus) => setDemoCollection(work.id, status, work.collection.revision),
    retry: false,
    onSuccess: async result => {
      cache.setQueryData(workKey(work.id), result)
      setFeedback(`已标记${collectionLabels[result.collection.status!]}（本地示范）`)
      announce(`《${result.title}》已标记${collectionLabels[result.collection.status!]} · 本地示范`)
      await Promise.all([
        cache.invalidateQueries({queryKey: ['demo-catalog']}),
        cache.invalidateQueries({queryKey: ['demo-recommendations']}),
      ])
    },
  })
  const current = work.collection.status
  const next: CollectionStatus | null = current === 'wish' ? 'watching' : current === 'watching' ? 'completed' : current === null ? 'wish' : null
  const quickLabel = current === 'wish' ? '开始看' : current === 'watching' ? '标记看过' : '加入想看'
  function change(status: CollectionStatus) {
    if (!pending && status !== current) { setFeedback(''); save.mutate(status) }
  }
  return <div className={`collection-control ${compact ? 'compact' : ''}`}>
    <div className="collection-buttons">
      {next && <button className={compact ? 'collection-quick' : 'button primary'} disabled={pending} onClick={() => change(next)} aria-label={`《${work.title}》${quickLabel}`}>
        <Icon name={next === 'completed' ? 'check' : next === 'watching' ? 'watching' : 'bookmark'} size={compact ? 14 : 18} />{pending ? '保存中…' : quickLabel}
      </button>}
      <label className="collection-picker" title="更改观看状态">
        <span className="sr-only">《{work.title}》观看状态</span>
        <select aria-label={`《${work.title}》观看状态`} value={current ?? ''} disabled={pending} onChange={event => change(event.target.value as CollectionStatus)}>
          {!current && <option value="" disabled>未收藏</option>}
          {Object.entries(collectionLabels).map(([status, label]) => <option key={status} value={status}>{label}</option>)}
        </select>
      </label>
    </div>
    {save.isError && <div className="collection-error" role="alert"><span>{save.error.message}</span><button className="text-button" onClick={async () => { await Promise.all([cache.invalidateQueries({queryKey: workKey(work.id)}), cache.invalidateQueries({queryKey: ['demo-catalog']})]); save.reset() }}>刷新状态</button></div>}
    {!compact && <p className="collection-feedback" role="status">{feedback || (pending ? '正在保存本地示范状态…' : '仅修改本地示范，不同步到 Bangumi。')}</p>}
  </div>
}
