import { DisclosureSummary } from './ui/DisclosureSummary'
import { Button } from './ui/Button'
import { useState } from 'react'
import { useInfiniteQuery } from '@tanstack/react-query'
import { Link, useLocation } from 'react-router-dom'
import { browserZone, getTimeline } from '../api/history'
import type { TimelineFilters } from '../api/history'
import type { TimelineItem } from '../api/historyTypes'
import { HistoryFeedback, useHistoryMutation } from './useHistoryMutation'
import { HistoryEditor, type HistoryEdit, useHistoryEditor } from './HistoryEditor'
import { episodeLabel, eventSummary, recordLabels, timelineGroups, timeLabel } from './historyPresentation'
import { Icon } from './Icon'

export function RecordActions({item, launch}: {item: TimelineItem; launch: (edit: HistoryEdit) => void}) {
  const mutation = useHistoryMutation(item.work_id)
  const [confirm, setConfirm] = useState(false)
  return <div className="history-record-actions">
    <Button type="button" variant="link" className="text-button" disabled={mutation.busy || Boolean(mutation.pending)} onClick={() => launch({mode: 'edit', item})}>修正</Button>
    {item.item_type === 'record' && <Button type="button" variant="link" className="text-button" disabled={mutation.busy || Boolean(mutation.pending)} onClick={() => setConfirm(!confirm)}>撤销误记</Button>}
    {confirm && item.item_type === 'record' && <div className="notice" role="alert"><p>撤销这次记录？Bangumi 的已看状态会保留。</p><Button type="button" variant="link" className="text-button" disabled={mutation.busy || Boolean(mutation.pending)} onClick={() => {
      void mutation.save.mutateAsync({path: `/watch-records/${item.id}/retract`, method: 'POST', body: {expected_revision: item.revision}}).then(() => setConfirm(false)).catch(() => {})
    }}>确认撤销</Button><Button type="button" variant="link" className="text-button" onClick={() => setConfirm(false)}>保留记录</Button></div>}
    {mutation.save.isError && <p className="notice error" role="alert">{mutation.save.error.message}</p>}
    {(confirm || mutation.save.isError || mutation.save.isPending) && <HistoryFeedback mutation={mutation} />}
  </div>
}
export function HistoryTimeline({filters, compact = false, empty = true}: {filters: TimelineFilters; compact?: boolean; empty?: boolean}) {
  const location = useLocation()
  const editor = useHistoryEditor()
  const query = useInfiniteQuery({queryKey: ['timeline', {...filters, timezone: browserZone()}],
    queryFn: ({pageParam, signal}) => getTimeline(filters, pageParam, signal), initialPageParam: 0,
    getNextPageParam: last => last.offset + last.items.length < last.total ? last.offset + last.items.length : undefined,
    retry: false, refetchOnWindowFocus: false,
  })
  const items = query.data?.pages.flatMap(page => page.items) ?? []
  const groups = timelineGroups(items, browserZone())
  const days = new Map<string, typeof groups>()
  for (const group of groups) days.set(group.label, [...(days.get(group.label) ?? []), group])
  return <div className={`history-timeline ${compact ? 'is-compact' : ''}`}>
    {query.isPending && <p className="timeline-loading" role="status">正在读取观看记录…</p>}
    {query.isError && <div className="notice error" role="alert"><p>{query.error.message}{query.data ? ' 上次的记录仍保留。' : ''}</p><Button variant="link" className="text-button" onClick={() => {void query.refetch()}}>重试</Button></div>}
    {empty && query.data && !groups.length && !query.isError && <div className="timeline-empty"><Icon name="history" size={26} /><h3>{filters.time === 'unknown' ? '没有日期待补的记录' : '这段时间，还没有留下记录'}</h3><p>从一部作品、一集动画开始。过去看过的，也可以慢慢补回来。</p>{!compact && <Link className="button secondary" to="/library/completed">去看看我的作品</Link>}</div>}
    <ol className="timeline-days">{[...days].map(([day, entries]) => <li key={day} className="timeline-day">
      <div className="timeline-date"><time dateTime={/^\d{4}-\d{2}-\d{2}$/.test(day) ? day : undefined} aria-label={day}>{/^\d{4}-\d{2}-\d{2}$/.test(day) ? <><small>{day.slice(0, 4)}</small><strong>{day.slice(5).replace('-', '.')}</strong></> : day}</time><span className="timeline-date-dot" /></div>
      <div className="timeline-day-events">{entries.map(group => {
        const first = group.items[0], work = first.work, title = work.name_cn || work.name
        return <article key={group.key} className="timeline-event">
          {!compact && <Link className="timeline-poster" to={`/subjects/${work.id}#watching`} state={{from: location.pathname + location.search}} aria-label={`查看《${title}》`}><Icon name="library" size={22} />{work.image_url && <img referrerPolicy="no-referrer" src={work.image_url} alt="" loading="lazy" onError={e => {e.currentTarget.style.visibility = 'hidden'}} />}</Link>}
          <div className="timeline-event-content">
            {!compact && <Link className="timeline-work-title" to={`/subjects/${work.id}#watching`} state={{from: location.pathname + location.search}}>{title}</Link>}
            <p className="timeline-event-story">{eventSummary(group.items)}</p>
            <details className="timeline-event-detail"><summary aria-label={`查看《${title}》这次记录的详情`}><Icon name="more" size={18} /><span className="sr-only">记录详情与修正</span></summary>
              <ol className="history-record-list">{group.items.map(item => <li key={item.id}>
                <strong>{item.item_type === 'baseline' ? '过去看过' : item.kind === 'episode_completed' ? `看完 ${item.episode ? episodeLabel(item.episode) : '一集'}` : recordLabels[item.kind]}</strong>
                <p>{timeLabel(item.watch_time)}</p>
                <details className="record-source"><DisclosureSummary>来源与录入时间</DisclosureSummary><p>{item.source.kind === 'manual' ? '手动记录' : item.source.kind === 'emby' ? 'Emby 观看记录' : 'Bangumi 历史基线'}{item.item_type === 'record' && ` · ${new Date(item.recorded_at).toLocaleString()}`}</p></details>
                <RecordActions item={item} launch={edit => editor.launch({id: work.id, title}, edit)} />
              </li>)}</ol>
            </details>
          </div>
        </article>
      })}</div>
    </li>)}</ol>
    {query.hasNextPage && <Button variant="link" className="text-button timeline-more" disabled={query.isFetchingNextPage} onClick={() => {void query.fetchNextPage()}}>{query.isFetchingNextPage ? '读取中…' : '更早的记录'}<Icon name="down" size={14} /></Button>}
    {query.data && query.data.pages[0].unknown_total > 0 && filters.time !== 'unknown' && !compact && <Link className="timeline-undated" to="/history?time=unknown">还有一些故事，记不清具体日期<Icon name="arrow" size={15} /></Link>}
    {editor.state && !editor.open && <Button variant="link" className="text-button" onClick={() => {if (editor.state) editor.launch(editor.state.work, editor.state.edit)}}>继续编辑草稿</Button>}
    {editor.state && <HistoryEditor key={editor.state.key} work={editor.state.work} edit={editor.state.edit} open={editor.open} onClose={editor.close} />}
  </div>
}
