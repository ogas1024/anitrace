import { Button } from './ui/Button'
import { useId, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { getWatching, watchingKey } from '../api/history'
import type { WorkDetail } from '../api/types'
import { HistoryEditor, useHistoryEditor } from './HistoryEditor'
import { EpisodeBrowser } from './EpisodeBrowser'
import { WorkHistory } from './WorkHistory'
import { QuickWatchDialog, type QuickWatch } from './QuickWatchDialog'
import { HistoryFeedback, useHistoryMutation } from './useHistoryMutation'
import { episodeLabel } from './historyPresentation'

export function WatchingPanel({work}: {work: WorkDetail}) {
  const query = useQuery({queryKey: watchingKey(work.id), queryFn: ({signal}) => getWatching(work.id, 0, signal), retry: false, refetchOnWindowFocus: false})
  const tabId = useId()
  const [tab, setTab] = useState<'episodes' | 'history'>('episodes')
  const [historyMounted, setHistoryMounted] = useState(false)
  const selection = useRef(0)
  const [quick, setQuick] = useState<{target: QuickWatch; key: number} | null>(null)
  const [ignored, setIgnored] = useState<string | null>(null)
  const editor = useHistoryEditor(), mutation = useHistoryMutation(work.id)
  const data = query.data
  const disabled = mutation.busy || Boolean(mutation.pending) || !data || query.isRefetchError
  const hintKey = `${data?.hint}:${work.collection.revision}`
  const anchor = data?.episodes.find(ep => ep.episode_id === data.resume_point?.episode_id)
  return <section id="watching" className="watching-section" aria-labelledby="watching-heading">
    <div className="watching-heading"><div><h2 id="watching-heading">观看</h2>{anchor && <p className="watching-position">{data?.resume_point?.position_seconds === 0 ? '接着看 ' : '看到 '}{episodeLabel(anchor)}{data?.resume_point?.position_seconds != null && data.resume_point.position_seconds > 0 && ` · ${Math.floor(data.resume_point.position_seconds / 60)} 分钟`}</p>}</div>
    </div>
    {query.isPending && <p role="status">正在读取观看信息…</p>}
    {query.isError && <p className="notice error" role="alert">{query.error.message}<Button variant="link" className="text-button" onClick={() => {void query.refetch()}}>重试</Button></p>}
    {data && <>
      <div className="watching-tabs"><div className="watching-tab-buttons" role="tablist" aria-label="集数与观看历程" onKeyDown={event => {
        if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {event.preventDefault(); const next = tab === 'episodes' ? 'history' : 'episodes'; if (next === 'history') setHistoryMounted(true); setTab(next); event.currentTarget.querySelector<HTMLButtonElement>(`[id="${tabId}-${next}"]`)?.focus()}
      }}><button id={`${tabId}-episodes`} role="tab" aria-controls={`${tabId}-episode-panel`} tabIndex={tab === 'episodes' ? 0 : -1} aria-selected={tab === 'episodes'} onClick={() => setTab('episodes')}>集数</button><button id={`${tabId}-history`} role="tab" aria-controls={`${tabId}-history-panel`} tabIndex={tab === 'history' ? 0 : -1} aria-selected={tab === 'history'} onClick={() => {setHistoryMounted(true); setTab('history')}}>观看历程</button></div>{tab === 'history' && <button className="watching-add" onClick={() => editor.launch(work, {mode: 'record'})}>补录</button>}</div>
      <div id={`${tabId}-episode-panel`} role="tabpanel" aria-labelledby={`${tabId}-episodes`} hidden={tab !== 'episodes'}><EpisodeBrowser work={work} watching={data} active={tab === 'episodes'} disabled={disabled} onSelect={target => setQuick({target, key: ++selection.current})} /></div>
      <div id={`${tabId}-history-panel`} role="tabpanel" aria-labelledby={`${tabId}-history`} hidden={tab !== 'history'}>{historyMounted && <WorkHistory work={work} watching={data} launch={edit => editor.launch(work, edit)} />}</div>
      {data.hint && ignored !== hintKey && <aside className="watching-hint"><p>状态已从 Bangumi 更新，观看日期可在历程里补充。</p><Button variant="link" className="text-button" onClick={() => setIgnored(hintKey)}>忽略提示</Button></aside>}
      <HistoryFeedback mutation={mutation} quiet />
    </>}
    {quick && <QuickWatchDialog key={quick.key} work={work} target={quick.target} onClose={() => setQuick(current => current === quick ? null : current)} />}
    {editor.state && <HistoryEditor key={editor.state.key} work={editor.state.work} edit={editor.state.edit} open={editor.open} onClose={editor.close} />}
  </section>
}
