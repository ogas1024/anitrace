import { useId, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { getWatching, watchingKey } from '../api/history'
import type { WorkDetail } from '../api/types'
import { HistoryEditor, useHistoryEditor } from './HistoryEditor'
import { EpisodeBrowser } from './EpisodeBrowser'
import { WorkHistory } from './WorkHistory'
import { QuickWatchDialog, type QuickWatch } from './QuickWatchDialog'
import { HistoryFeedback, useHistoryMutation } from './useHistoryMutation'
import { episodeLabel } from './historyPresentation'
import { Icon } from './Icon'

export function WatchingPanel({work}: {work: WorkDetail}) {
  const query = useQuery({queryKey: watchingKey(work.id), queryFn: ({signal}) => getWatching(work.id, 0, signal), retry: false, refetchOnWindowFocus: false})
  const tabId = useId()
  const [tab, setTab] = useState<'episodes' | 'history'>('episodes')
  const [historyMounted, setHistoryMounted] = useState(false)
  const [quick, setQuick] = useState<QuickWatch | null>(null)
  const [ignored, setIgnored] = useState<string | null>(null)
  const editor = useHistoryEditor(), mutation = useHistoryMutation(work.id)
  const data = query.data, run = data?.current_run ?? null
  const disabled = mutation.busy || Boolean(mutation.pending) || !data || query.isRefetchError
  const again = work.collection.status === 'completed' || data?.baseline || data?.runs.length
  const nextAction = run ? run.state === 'paused' ? 'resume' : 'finish' : again ? 'rewatch' : 'start'
  const hintKey = `${data?.hint}:${work.collection.revision}`
  const anchor = data?.episodes.find(ep => ep.episode_id === data.resume_point?.episode_id)
  return <section id="watching" className="watching-section" aria-labelledby="watching-heading">
    <div className="watching-heading"><div><h2 id="watching-heading">{run ? run.state === 'paused' ? '这次，先放一放' : '正在看' : '观看'}</h2>{anchor && <p className="watching-position">看到 {episodeLabel(anchor)}{data?.resume_point?.position_seconds != null && ` · ${Math.floor(data.resume_point.position_seconds / 60)} 分钟`}</p>}</div>
      {data && <div className="watching-heading-actions"><button className="button primary" disabled={disabled} onClick={() => setQuick({kind: 'action', action: nextAction, run})}>{nextAction === 'resume' ? '继续观看' : nextAction === 'finish' ? '这次看完了' : nextAction === 'rewatch' ? '再次观看' : '开始观看'}<Icon name={nextAction === 'finish' ? 'check' : 'arrow'} size={16} /></button>
      <details className="watching-more"><summary aria-label="更多观看操作"><Icon name="more" size={21} /></summary><div className="watching-more-menu">
        <button disabled={disabled} onClick={() => editor.launch(work, {mode: 'record'})}>补录过去的观看</button>
        <button disabled={disabled} onClick={() => editor.launch(work, {mode: 'resume'})}>精确续看位置 / 批量标记</button>
        {run && <button disabled={disabled} onClick={() => setQuick({kind: 'action', action: run.state === 'paused' ? 'resume' : 'pause', run})}>{run.state === 'paused' ? '继续这次观看' : '暂时搁置'}</button>}
        {run && <button disabled={disabled} onClick={() => setQuick({kind: 'action', action: 'abandon', run})}>结束这次观看</button>}
        {!run && <button disabled={disabled} onClick={() => setQuick({kind: 'action', action: 'finish', run: null})}>记录整部看完</button>}
      </div></details></div>}
    </div>
    {query.isPending && <p role="status">正在读取观看信息…</p>}
    {query.isError && <p className="notice error" role="alert">{query.error.message}<button className="text-button" onClick={() => {void query.refetch()}}>重试</button></p>}
    {data && <>
      <div className="watching-tabs"><div className="watching-tab-buttons" role="tablist" aria-label="集数与观看历程" onKeyDown={event => {
        if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {event.preventDefault(); const next = tab === 'episodes' ? 'history' : 'episodes'; if (next === 'history') setHistoryMounted(true); setTab(next); event.currentTarget.querySelector<HTMLButtonElement>(`[id="${tabId}-${next}"]`)?.focus()}
      }}><button id={`${tabId}-episodes`} role="tab" aria-controls={`${tabId}-episode-panel`} tabIndex={tab === 'episodes' ? 0 : -1} aria-selected={tab === 'episodes'} onClick={() => setTab('episodes')}>集数</button><button id={`${tabId}-history`} role="tab" aria-controls={`${tabId}-history-panel`} tabIndex={tab === 'history' ? 0 : -1} aria-selected={tab === 'history'} onClick={() => {setHistoryMounted(true); setTab('history')}}>观看历程</button></div>{tab === 'history' && <button className="watching-add" onClick={() => editor.launch(work, {mode: 'record'})}>补录</button>}</div>
      <div id={`${tabId}-episode-panel`} role="tabpanel" aria-labelledby={`${tabId}-episodes`} hidden={tab !== 'episodes'}><EpisodeBrowser work={work} watching={data} active={tab === 'episodes'} disabled={disabled} onSelect={setQuick} /></div>
      <div id={`${tabId}-history-panel`} role="tabpanel" aria-labelledby={`${tabId}-history`} hidden={tab !== 'history'}>{historyMounted && <WorkHistory work={work} watching={data} launch={edit => editor.launch(work, edit)} />}</div>
      {data.hint && ignored !== hintKey && <aside className="watching-hint"><p>{data.hint === 'rewatch_or_state_correction' ? 'Bangumi 已改为在看。如果是重看，可以从“再次观看”开始这一轮。' : 'Bangumi 状态有变化，观看日期还没确定。可以稍后在历程里补上。'}</p><button className="text-button" onClick={() => setIgnored(hintKey)}>忽略提示</button></aside>}
      <HistoryFeedback mutation={mutation} quiet />
    </>}
    {quick && <QuickWatchDialog work={work} target={quick} onClose={() => setQuick(null)} />}
    {editor.state && <HistoryEditor key={editor.state.key} work={editor.state.work} edit={editor.state.edit} open={editor.open} onClose={editor.close} />}
  </section>
}
