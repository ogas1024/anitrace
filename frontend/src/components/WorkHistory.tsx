import { Button } from './ui/Button'
import { useState } from 'react'
import { useInfiniteQuery } from '@tanstack/react-query'
import { getViewings, type TimelineFilters } from '../api/history'
import type { Run, Watching, TimelineItem } from '../api/historyTypes'
import type { WorkDetail } from '../api/types'
import { HistoryTimeline, RecordActions } from './HistoryTimeline'
import type { HistoryEdit } from './HistoryEditor'
import { runLabel, timeLabel } from './historyPresentation'
import { Icon } from './Icon'

function ViewingTimeline({filters}: {filters: TimelineFilters}) {
  return <><HistoryTimeline filters={filters} compact empty={false} /><HistoryTimeline filters={{...filters, time: 'unknown'}} compact empty={false} /></>
}

function RunHistory({run, label, first, count, edit}: {run: Run; label: string; first: boolean; count: number; edit: () => void}) {
  const [open, setOpen] = useState(first), [opened, setOpened] = useState(first)
  const state = run.state === 'active' ? '正在看' : run.state === 'paused' ? '暂时搁置' : run.result === 'completed' ? '已看完' : '已结束'
  return <section className={`watch-run ${open ? 'is-open' : ''}`}>
    <button className="watch-run-heading" aria-expanded={open} onClick={() => {setOpened(true); setOpen(!open)}}><div><h3>{label}<span className={`run-state ${run.state}`}>{state}</span></h3><p>{timeLabel(run.start_time)}{run.state === 'ended' && ` — ${timeLabel(run.end_time)}`}</p>{count > 0 && <p className="run-episode-count">留下了 {count} 集的记录</p>}</div><Icon name="down" size={17} /></button>
    {opened && <div className="watch-run-body" hidden={!open}><div className="watch-run-tools"><Button variant="link" className="text-button" onClick={edit}>调整这次观看</Button></div><ViewingTimeline filters={{workId: run.work_id, runId: run.id}} /></div>}
  </section>
}

function CompletionHistory({item, label, launch}: {item: TimelineItem; label: string; launch: (edit: HistoryEdit) => void}) {
  return <section className="watch-run watch-completion"><div className="watch-run-heading"><div><h3>{label}<span className="run-state ended">已看完</span></h3><p>{timeLabel(item.watch_time)}</p></div><details className="timeline-event-detail"><summary aria-label="查看这次观看的详情"><Icon name="more" size={18} /></summary><RecordActions item={item} launch={launch} /></details></div></section>
}

export function WorkHistory({work, watching, launch}: {work: WorkDetail; watching: Watching; launch: (edit: HistoryEdit) => void}) {
  const query = useInfiniteQuery({queryKey: ['viewings', work.id], initialPageParam: 0,
    queryFn: ({pageParam, signal}) => getViewings(work.id, pageParam, signal),
    getNextPageParam: last => last.offset + last.items.length < last.total ? last.offset + last.items.length : undefined, retry: false, refetchOnWindowFocus: false})
  const pages = query.data?.pages, summary = pages?.[0]
  const items = pages?.flatMap(page => page.items) ?? []
  const [independent, setIndependent] = useState(false)
  const workSummary = {id: work.id, bangumi_subject_id: work.bangumi_subject_id, name: work.original_title, name_cn: work.title, image_url: work.image_url}
  return <div className="work-history">
    {query.isPending && <p role="status">正在读取观看历程…</p>}
    {query.isError && <p role="alert">历史暂时没能刷新。<Button variant="link" className="text-button" onClick={() => {void query.refetch()}}>重试</Button></p>}
    {summary && (summary.total <= 1 ? <div className="single-viewing-history">
      {items[0]?.run && <div className="watch-run-tools"><Button variant="link" className="text-button" onClick={() => {const run = items[0].run; if (run) launch({mode: 'run', run})}}>调整这次观看</Button></div>}
      <ViewingTimeline filters={{workId: work.id}} />
      {summary.total === 0 && summary.loose_episode_count === 0 && !watching.baseline && <p className="muted">还没有观看记录，可以从一集开始，也可以补录过去的观看。</p>}
    </div> : <>
      {items.map((viewing, i) => viewing.run ? <RunHistory key={viewing.run.id} run={viewing.run} label={runLabel(viewing.number)} first={i === 0} count={watching.run_progress.find(p => p.run_id === viewing.run?.id)?.completed_episode_count ?? 0} edit={() => {if (viewing.run) launch({mode: 'run', run: viewing.run})}} /> : <CompletionHistory key={viewing.completion.id} item={{...viewing.completion, item_type: 'record', episode: null, work: workSummary}} label={runLabel(viewing.number)} launch={launch} />)}
      {watching.baseline && <div className="watch-baseline"><Icon name="history" size={20} /><div><h3>以前也看过</h3><p>{timeLabel(watching.baseline.watch_time)}</p></div><Button variant="link" className="text-button" onClick={() => launch({mode: 'edit', item: {...watching.baseline!, item_type: 'baseline', work: workSummary}})}>补个日期</Button></div>}
      {summary.loose_episode_count > 0 && <div className="standalone-history"><Button variant="link" className="text-button" aria-expanded={independent} onClick={() => setIndependent(!independent)}>零散的集记录<Icon name="down" size={15} /></Button>{independent && <ViewingTimeline filters={{workId: work.id, standalone: true, episodesOnly: true}} />}</div>}
    </>)}
    {query.hasNextPage && <Button variant="link" className="text-button" disabled={query.isFetchingNextPage} onClick={() => {void query.fetchNextPage()}}>更早的观看</Button>}
  </div>
}
