import { useState } from 'react'
import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { getTimeline, getWatching, watchingKey } from '../api/history'
import type { WorkDetail } from '../api/types'
import { HistoryEditor, useHistoryEditor, type HistoryEdit } from './HistoryEditor'
import { HistoryTimeline } from './HistoryTimeline'
import { episodeLabel, timeLabel } from './historyPresentation'
import { HistoryFeedback, useHistoryMutation } from './useHistoryMutation'
import { Icon } from './Icon'

export function WatchingPanel({work}: {work: WorkDetail}) {
  const query = useQuery({queryKey: watchingKey(work.id), queryFn: ({signal}) => getWatching(work.id, 0, signal), retry: false, refetchOnWindowFocus: false})
  const [historyOpen, setHistoryOpen] = useState(false)
  const [historyMounted, setHistoryMounted] = useState(false)
  const runs = useInfiniteQuery({queryKey: ['watching', work.id, 'runs'], enabled: historyOpen, queryFn: ({pageParam, signal}) => getWatching(work.id, pageParam, signal), initialPageParam: 0,
    getNextPageParam: last => last.offset + last.runs.length < last.total ? last.offset + last.runs.length : undefined, retry: false, refetchOnWindowFocus: false})
  const recent = useQuery({queryKey: ['timeline', {workId: work.id}], queryFn: ({signal}) => getTimeline({workId: work.id}, 0, signal), retry: false, refetchOnWindowFocus: false})
  const editor = useHistoryEditor()
  const mutation = useHistoryMutation(work.id)
  const [runFilter, setRunFilter] = useState('')
  const [unknown, setUnknown] = useState(false)
  const [ignoredHint, setIgnoredHint] = useState<string | null>(null)
  const data = query.data
  const current = data?.current_run ?? null
  const anchor = data?.resume_point
  const ep = data?.episodes.find(ep => ep.episode_id === anchor?.episode_id)
  const latest = recent.data?.items.find(item => item.item_type === 'record' && item.kind === 'episode_completed' && item.run_id === (current?.id ?? null))
  const disabled = mutation.busy || !data || query.isRefetchError
  const blocked = (edit: HistoryEdit) => disabled || Boolean(mutation.pending) && !editor.matches(work, edit)
  const hintKey = `${data?.hint}:${work.collection.revision}`
  return <section id="watching" className="watching-section" aria-labelledby="watching-heading">
    <div className="section-heading"><h2 id="watching-heading">观看</h2><Icon name="history" size={19} /></div>
    {query.isPending && <p role="status">正在读取本轮与续看位置…</p>}
    {query.isError && <p role="alert" className="notice error">{query.error.message} {data ? '仍保留上次内容。' : ''}<button className="text-button" onClick={() => {void query.refetch()}}>重读观看信息</button></p>}
    {data && <>
      <div className="watching-summary"><div><p className="watching-run">{current ? current.state === 'paused' ? '本轮已暂停' : '本轮进行中' : '尚无进行中的轮次'}</p><p className="muted">{current ? `开始于 ${timeLabel(current.start_time)}` : data.baseline ? '过去曾看过；历史不推断精确次数。' : '可以只记录开始和完成，也可以单独补录。'}</p></div>
        <div className="history-actions">{current ? <>
          <button className="button primary" disabled={blocked({mode: 'action', action: current.state === 'paused' ? 'resume' : 'finish', run: current})} onClick={() => editor.launch(work, {mode: 'action', action: current.state === 'paused' ? 'resume' : 'finish', run: current})}>{current.state === 'paused' ? '继续本轮' : '本轮看完'}</button>
          {current.state === 'paused' && <button className="button secondary" disabled={blocked({mode: 'action', action: 'finish', run: current})} onClick={() => editor.launch(work, {mode: 'action', action: 'finish', run: current})}>本轮看完</button>}
          {current.state === 'active' && <button className="button secondary" disabled={blocked({mode: 'action', action: 'pause', run: current})} onClick={() => editor.launch(work, {mode: 'action', action: 'pause', run: current})}>暂停追番</button>}
        </> : <><button className="button primary" disabled={blocked({mode: 'action', action: work.collection.status === 'completed' || data.baseline || data.runs.length ? 'rewatch' : 'start', run: null})} onClick={() => editor.launch(work, {mode: 'action', action: work.collection.status === 'completed' || data.baseline || data.runs.length ? 'rewatch' : 'start', run: null})}>{work.collection.status === 'completed' || data.baseline || data.runs.length ? '再次观看' : '开始观看'}</button><button className="button secondary" disabled={blocked({mode: 'action', action: 'finish', run: null})} onClick={() => editor.launch(work, {mode: 'action', action: 'finish', run: null})}>记录整部看完</button></>}</div>
      </div>
      {anchor && <p className="watching-resume">{anchor.position_seconds === null ? '已经看到' : '续看位置'}：{ep ? episodeLabel(ep) : '章节资料暂缺'}{anchor.position_seconds !== null && ` · ${Math.floor(anchor.position_seconds / 60)}:${String(Math.floor(anchor.position_seconds % 60)).padStart(2, '0')}（尚未看完）`}</p>}
      {latest?.item_type === 'record' && <p className="muted">最近有日期的集完成：{latest.episode ? episodeLabel(latest.episode) : '一集'} · {timeLabel(latest.watch_time)}。缺集记录不代表没看过。</p>}
      {data.hint && ignoredHint !== hintKey && <aside className="watching-hint"><p>{data.hint === 'rewatch_or_state_correction' ? '官网状态已变化。这是再次观看，还是仅整理收藏？只有明确记录才会开启新轮。' : '官网状态已变化，未推断观看日期。可在作品历史中修正轮次、补完成时间。'}</p><button className="text-button" onClick={() => setIgnoredHint(hintKey)}>忽略提示</button></aside>}
      <div className="history-actions watching-secondary">
        <button className="text-button" disabled={blocked({mode: 'record', kind: 'episode_completed'})} onClick={() => editor.launch(work, {mode: 'record', kind: 'episode_completed'})}>记一集</button>
        <button className="text-button" disabled={blocked({mode: 'record'})} onClick={() => editor.launch(work, {mode: 'record'})}>补录观看</button>
        <button className="text-button" disabled={blocked({mode: 'resume'})} onClick={() => editor.launch(work, {mode: 'resume'})}>已经看到</button>
        <button className="text-button" aria-expanded={historyOpen} onClick={() => {setHistoryMounted(true); setHistoryOpen(!historyOpen)}}>作品历史<Icon name="down" size={14} /></button>
      </div>
      <HistoryFeedback mutation={mutation} />
      {historyMounted && <div className="work-history" hidden={!historyOpen}>
        <div className="history-filters"><label>观看轮次<select value={runFilter} onChange={e => setRunFilter(e.target.value)}><option value="">全部经历与基线</option>{runs.data?.pages.flatMap(page => page.runs).map(run => <option key={run.id} value={run.id}>{timeLabel(run.start_time)} · {run.state === 'active' ? '进行中' : run.state === 'paused' ? '已暂停' : run.result === 'completed' ? '看完' : run.result === 'abandoned' ? '放弃' : '结果待补'}</option>)}</select></label><label className="history-checkbox"><input type="checkbox" checked={unknown} onChange={e => setUnknown(e.target.checked)} />只看未知时间</label></div>
        {runs.isError && <p role="alert">轮次读取失败。<button className="text-button" onClick={() => {void runs.refetch()}}>重读轮次</button></p>}
        {runs.hasNextPage && <button className="text-button" disabled={runs.isFetchingNextPage} onClick={() => {void runs.fetchNextPage()}}>更多轮次</button>}
        {runFilter && runs.data?.pages.flatMap(p => p.runs).filter(run => run.id === runFilter).map(run => <div key={run.id} className="history-run-tools"><p>开始 {timeLabel(run.start_time)} · 结束 {timeLabel(run.end_time)}</p><button className="text-button" disabled={blocked({mode: 'run', run})} onClick={() => editor.launch(work, {mode: 'run', run})}>修正本轮起止与结果</button>{run.id === current?.id && <button className="text-button" disabled={blocked({mode: 'action', action: 'abandon', run})} onClick={() => editor.launch(work, {mode: 'action', action: 'abandon', run})}>放弃本轮</button>}</div>)}
        <HistoryTimeline filters={{workId: work.id, runId: runFilter || undefined, time: unknown ? 'unknown' : 'known'}} compact />
      </div>}
    </>}
    {editor.state && <HistoryEditor key={editor.state.key} work={editor.state.work} edit={editor.state.edit} open={editor.open} onClose={editor.close} />}
  </section>
}
