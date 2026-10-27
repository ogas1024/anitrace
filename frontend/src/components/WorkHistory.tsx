import { useState } from 'react'
import { useInfiniteQuery } from '@tanstack/react-query'
import { getWatching } from '../api/history'
import type { Run, Watching } from '../api/historyTypes'
import type { WorkDetail } from '../api/types'
import { HistoryTimeline } from './HistoryTimeline'
import type { HistoryEdit } from './HistoryEditor'
import { runLabel, timeLabel } from './historyPresentation'
import { Icon } from './Icon'

function RunHistory({run, label, first, count, edit}: {run: Run; label: string; first: boolean; count: number; edit: () => void}) {
  const [open, setOpen] = useState(first), [opened, setOpened] = useState(first), [unknown, setUnknown] = useState(false)
  const state = run.state === 'active' ? '正在看' : run.state === 'paused' ? '暂时搁置' : run.result === 'completed' ? '已看完' : run.result === 'abandoned' ? '已结束' : '日期待补'
  return <section className={`watch-run ${open ? 'is-open' : ''}`}>
    <button className="watch-run-heading" aria-expanded={open} onClick={() => {setOpened(true); setOpen(!open)}}><div><h3>{label}<span className={`run-state ${run.state}`}>{state}</span></h3><p>{timeLabel(run.start_time)}{run.state === 'ended' && ` — ${timeLabel(run.end_time)}`}</p>{count > 0 && <p className="run-episode-count">留下了 {count} 集的记录</p>}</div><Icon name="down" size={17} /></button>
    {opened && <div className="watch-run-body" hidden={!open}><div className="watch-run-tools"><button className="text-button" onClick={edit}>调整这次观看</button><button className="text-button" aria-pressed={unknown} onClick={() => setUnknown(!unknown)}>{unknown ? '返回有日期的记录' : '查看日期待补的记录'}</button></div><HistoryTimeline filters={{workId: run.work_id, runId: run.id, time: unknown ? 'unknown' : 'known'}} compact empty={false} /></div>}
  </section>
}
export function WorkHistory({work, watching, launch}: {work: WorkDetail; watching: Watching; launch: (edit: HistoryEdit) => void}) {
  const query = useInfiniteQuery({queryKey: ['watching', work.id, 'runs'], initialPageParam: 0,
    queryFn: ({pageParam, signal}) => getWatching(work.id, pageParam, signal),
    getNextPageParam: last => last.offset + last.runs.length < last.total ? last.offset + last.runs.length : undefined, retry: false, refetchOnWindowFocus: false})
  const runs = (query.data?.pages ?? [watching]).flatMap(page => page.runs.map((run, i) => ({run, label: runLabel(page.total - page.offset - i, Boolean(page.baseline))})))
  const [independent, setIndependent] = useState(false), [unknown, setUnknown] = useState(false)
  return <div className="work-history">
    {query.isError && <p role="alert">历史暂时没能刷新。<button className="text-button" onClick={() => {void query.refetch()}}>重试</button></p>}
    {runs.map(({run, label}, i) => <RunHistory key={run.id} run={run} label={label} first={i === 0} count={watching.run_progress.find(p => p.run_id === run.id)?.completed_episode_count ?? 0} edit={() => launch({mode: 'run', run})} />)}
    {query.hasNextPage && <button className="text-button" disabled={query.isFetchingNextPage} onClick={() => {void query.fetchNextPage()}}>更早的观看</button>}
    {watching.baseline && <div className="watch-baseline"><Icon name="history" size={20} /><div><h3>更早也曾看过 · 次数未确定</h3><p>{timeLabel(watching.baseline.watch_time)}；后续刷数为至少次数</p></div><button className="text-button" onClick={() => launch({mode: 'edit', item: {...watching.baseline!, item_type: 'baseline', work: {id: work.id, bangumi_subject_id: work.bangumi_subject_id, name: work.original_title, name_cn: work.title, image_url: work.image_url}}})}>补个日期</button></div>}
    <div className="standalone-history"><button className="text-button" aria-expanded={independent} onClick={() => setIndependent(!independent)}>零散观看与补录<Icon name="down" size={15} /></button>{independent && <><button className="text-button" aria-pressed={unknown} onClick={() => setUnknown(!unknown)}>{unknown ? '有日期' : '日期待补'}</button><HistoryTimeline filters={{workId: work.id, standalone: true, time: unknown ? 'unknown' : 'known'}} compact /></>}</div>
  </div>
}
