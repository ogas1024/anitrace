import { useState } from 'react'
import { useInfiniteQuery } from '@tanstack/react-query'
import { Link, useLocation } from 'react-router-dom'
import { browserZone, getTimeline } from '../api/history'
import type { TimelineFilters } from '../api/history'
import type { TimelineItem } from '../api/historyTypes'
import { HistoryFeedback, useHistoryMutation } from './useHistoryMutation'
import { HistoryEditor, type HistoryEdit, useHistoryEditor } from './HistoryEditor'
import { episodeLabel, recordLabels, timelineGroups, timeLabel } from './historyPresentation'
import { Icon } from './Icon'

function RecordActions({item, launch}: {item: TimelineItem; launch: (edit: HistoryEdit) => void}) {
  const mutation = useHistoryMutation(item.work_id)
  const [confirm, setConfirm] = useState(false)
  return <div className="history-record-actions">
    <button type="button" className="text-button" disabled={mutation.busy || Boolean(mutation.pending)} onClick={() => launch({mode: 'edit', item})}>修正</button>
    {item.item_type === 'record' && <button type="button" className="text-button" disabled={mutation.busy || Boolean(mutation.pending)} onClick={() => setConfirm(!confirm)}>撤销误记</button>}
    {confirm && item.item_type === 'record' && <div className="notice" role="alert"><p>撤销这条本地经历？不会取消 Bangumi 已看状态，也不会重开旧轮次。</p><button type="button" className="text-button" disabled={mutation.busy || Boolean(mutation.pending)} onClick={() => {
      void mutation.save.mutateAsync({path: `/watch-records/${item.id}/retract`, method: 'POST', body: {expected_revision: item.revision}}).then(() => setConfirm(false)).catch(() => {})
    }}>确认撤销</button><button type="button" className="text-button" onClick={() => setConfirm(false)}>保留记录</button></div>}
    {mutation.save.isError && <p className="notice error" role="alert">{mutation.save.error.message}</p>}
    {(confirm || mutation.save.isError || mutation.save.isPending) && <HistoryFeedback mutation={mutation} />}
  </div>
}
export function HistoryTimeline({filters, compact = false}: {filters: TimelineFilters; compact?: boolean}) {
  const location = useLocation()
  const editor = useHistoryEditor()
  const query = useInfiniteQuery({queryKey: ['timeline', {...filters, timezone: browserZone()}],
    queryFn: ({pageParam, signal}) => getTimeline(filters, pageParam, signal), initialPageParam: 0,
    getNextPageParam: last => last.offset + last.items.length < last.total ? last.offset + last.items.length : undefined,
    retry: false, refetchOnWindowFocus: false,
  })
  const items = query.data?.pages.flatMap(page => page.items) ?? []
  const groups = timelineGroups(items, browserZone())
  return <div className={`history-timeline ${compact ? 'is-compact' : ''}`}>
    {query.isPending && <p className="page-message" role="status">正在读取观看记录…</p>}
    {query.isError && <div className="notice error" role="alert"><p>{query.error.message}{query.data ? ' 上次读取的记录仍保留。' : ' 尚不能确认是否有历史。'}</p><button className="button secondary" onClick={() => {void query.refetch()}}>重读记录</button></div>}
    {query.data && !groups.length && !query.isError && <div className="library-empty"><Icon name="history" size={30} /><h2>{filters.time === 'unknown' ? '没有未知日期的记录' : '这里还没有观看记录'}</h2><p>可到作品详情补录；粗略年份和未知日期都可以保留。</p><Link className="button secondary" to="/library/completed">从看过的作品补录</Link></div>}
    {query.data && query.data.pages[0].unknown_total > 0 && filters.time !== 'unknown' && <p className="muted">另有 {query.data.pages[0].unknown_total} 项时间未知{!compact && <> · <Link className="history-work-link" to="/history?time=unknown">查看未知日期</Link></>}</p>}
    {groups.map(group => {
      const first = group.items[0]
      const work = first.work
      const title = work.name_cn || work.name
      const kinds = [...new Set(group.items.map(item => item.item_type === 'baseline' ? '曾经看过' : recordLabels[item.kind]))]
      const runId = first.item_type === 'record' ? first.run_id : null
      return <details key={group.key} className="history-group">
        <summary><div className="history-cover"><Icon name="library" size={22} />{work.image_url && <img referrerPolicy="no-referrer" src={work.image_url} alt="" loading="lazy" onError={e => {e.currentTarget.style.visibility = 'hidden'}} />}</div>
          <div className="history-group-copy"><p className="history-date">{group.label}</p><h3>{title}</h3><p>{kinds.join(' · ')}<span> · {group.items.length} 项</span></p><p className="history-scope">{first.item_type === 'baseline' ? '历史基线 · 不代表一次精确完成' : runId ? '整部观看中的经历' : '独立记录'}</p></div><Icon name="down" size={17} />
        </summary>
        <div className="history-group-body"><Link className="history-work-link" to={`/subjects/${work.id}#watching`} state={{from: location.pathname + location.search}}>查看作品与本轮<Icon name="external" size={13} /></Link>
          <ol className="history-record-list">{group.items.map(item => <li key={item.id}>
            <div><strong>{item.item_type === 'baseline' ? '过去曾看过' : item.kind === 'episode_completed' ? `看完 ${item.episode ? episodeLabel(item.episode) : '一集（章节资料暂缺）'}` : recordLabels[item.kind]}</strong><p>{timeLabel(item.watch_time)}</p><p className="muted">{item.source.kind === 'manual' ? '手动记录' : 'Bangumi 历史基线'}{item.item_type === 'record' && ` · 录入于 ${new Date(item.recorded_at).toLocaleString()}`}</p></div>
            <RecordActions item={item} launch={edit => editor.launch({id: work.id, title}, edit)} />
          </li>)}</ol>
        </div>
      </details>
    })}
    {query.hasNextPage && <button className="button secondary history-more" disabled={query.isFetchingNextPage} onClick={() => {void query.fetchNextPage()}}>{query.isFetchingNextPage ? '读取中…' : '加载更多记录'}</button>}
    {query.data && groups.length > 0 && <p className="muted history-count">已加载 {new Set(items.map(i => i.id)).size} / {query.data.pages[0].total} 项历史 · 按 {browserZone()} 分组；项数不代表观看次数</p>}
    {editor.state && !editor.open && <button className="text-button" onClick={() => {if (editor.state) editor.launch(editor.state.work, editor.state.edit)}}>继续编辑草稿</button>}
    {editor.state && <HistoryEditor key={editor.state.key} work={editor.state.work} edit={editor.state.edit} open={editor.open} onClose={editor.close} />}
  </div>
}
