import { Button } from './ui/Button'
import { useState } from 'react'
import { useInfiniteQuery } from '@tanstack/react-query'
import { getEpisodes } from '../api/history'
import type { Episode, Watching } from '../api/historyTypes'
import type { WorkDetail } from '../api/types'
import { Icon } from './Icon'
import type { QuickWatch } from './QuickWatchDialog'
import { episodeLabel } from './historyPresentation'

export function EpisodeBrowser({work, watching, disabled, active, onSelect}: {active: boolean; work: WorkDetail; watching: Watching; disabled: boolean; onSelect: (target: QuickWatch) => void}) {
  const run = watching.current_run
  const query = useInfiniteQuery({queryKey: ['episodes', work.id, run?.id ?? null], enabled: active, initialPageParam: 0,
    queryFn: ({pageParam, signal}) => getEpisodes(work.id, run?.id ?? null, pageParam, signal),
    getNextPageParam: last => last.offset + last.items.length < last.total ? last.offset + last.items.length : undefined,
    retry: false, refetchOnWindowFocus: false, staleTime: 60_000,
  })
  const [selectedType, setSelectedType] = useState('all')
  const episodes = (query.data?.pages.flatMap(page => page.items) ?? []).sort((a, b) => a.episode_type - b.episode_type || a.sort - b.sort || a.episode_id - b.episode_id)
  const regular = episodes.filter(ep => ep.episode_type === 0), special = episodes.filter(ep => ep.episode_type !== 0)
  const tiles = (rows: Episode[]) => <div className="episode-grid">{rows.map(ep => {
    const done = ep.run_completed || (!run && ep.episode_status === 'completed')
    const prior = Boolean(run && ep.episode_status === 'completed' && !ep.run_completed)
    const anchor = watching.resume_point?.episode_id === ep.episode_id
    const status = done ? run ? '本轮已记录' : '看过' : anchor ? '看到这里' : prior ? '上次已看' : ep.episode_status === 'dropped' ? '已跳过' : '未记录'
    return <button key={ep.episode_id} className={`episode-tile ${done ? 'is-watched' : ''} ${anchor ? 'is-resume' : ''}`} disabled={disabled} aria-haspopup="dialog" aria-label={`${episodeLabel(ep)}，${status}`} onClick={event => onSelect({kind: 'episode', anchor: event.currentTarget, episode: ep, run, episodeRevision: query.data?.pages[0].episode_revision ?? 0, canSync: work.collection.present && Boolean(query.data) && !query.data?.pages.some(p => p.stale), resumeRevision: watching.resume_point?.revision ?? 0})}>
      <span className="episode-tile-number">{ep.episode_type === 0 ? String(ep.sort).padStart(2, '0') : episodeLabel(ep).split(' · ')[0]}</span><span className="episode-tile-copy"><strong>{ep.name_cn || ep.name || '标题待补'}</strong><small>{status}</small></span><span className={`episode-tile-mark ${prior ? 'is-prior' : ''}`}>{done ? <Icon name="check" size={14} /> : anchor ? <Icon name="bookmark" size={13} /> : null}</span>
    </button>
  })}</div>
  return <div className="episode-browser">
    <div className="episode-browser-toolbar"><p>点一集，记下看到哪里。</p>{special.length > 0 && <div className="episode-type-tabs"><button aria-pressed={selectedType === 'all'} onClick={() => setSelectedType('all')}>正篇</button><button aria-pressed={selectedType === 'special'} onClick={() => setSelectedType('special')}>特别篇</button></div>}</div>
    {query.isPending && <div className="episode-skeleton" role="status" aria-label="正在读取集数">{Array.from({length: 8}, (_, i) => <span key={i} />)}</div>}
    {(query.isError || query.data?.pages.some(p => p.stale)) && <p className="notice error" role="alert">{query.error?.message ?? '集数信息暂未刷新，仍保留上次内容。'}<Button variant="link" className="text-button" onClick={() => {void query.refetch()}}>重试</Button></p>}
    {selectedType === 'all' ? tiles(regular) : tiles(special)}
    {query.data && !episodes.length && !query.isError && <p className="episode-no-chapters">没有可用的章节信息，也可以直接记下整部看完。</p>}
    {query.hasNextPage && <Button variant="link" className="text-button" disabled={query.isFetchingNextPage} onClick={() => {void query.fetchNextPage()}}>{query.isFetchingNextPage ? '读取中…' : '更多集数'}</Button>}
    {run && episodes.some(ep => ep.episode_status === 'completed' && !ep.run_completed) && <p className="episode-legend"><span className="prior-mark" />淡色标记是以前看过；这次的记录会单独留下。</p>}
  </div>
}
