import { useEffect } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { HistoryTimeline } from '../components/HistoryTimeline'
import { isDemoMode } from '../api/mode'

export function HistoryPage() {
  const [params, setParams] = useSearchParams()
  useEffect(() => { document.title = '观看记录 · AniTrace' }, [])
  const unknown = params.get('time') === 'unknown'
  function update(key: string, value: string) {setParams(previous => {const next = new URLSearchParams(previous); if (value) next.set(key, value); else next.delete(key); return next})}
  return <div className="library-page content-width history-page">
    <div className="library-heading"><div><p className="library-eyebrow">留住看过的故事</p><h1 tabIndex={-1}>观看记录</h1></div><Link className="button secondary" to="/library/completed">补录观看</Link></div>
    {isDemoMode ? <div className="library-empty"><h2>示范没有个人观看历史</h2><p>正式入口可补录、记集与查看时间线；演示收藏不会当作真实经历。</p></div> : <>
      <p className="history-intro">开始、暂停、看完，以及后来补回的记忆。观看记录由 AniTrace 保存。</p>
      <div className="history-filters"><div className="history-tabs" aria-label="观看时间分类"><button className={!unknown ? 'active' : ''} aria-pressed={!unknown} onClick={() => update('time', '')}>有日期</button><button className={unknown ? 'active' : ''} aria-pressed={unknown} onClick={() => update('time', 'unknown')}>时间未知</button></div>
      {!unknown && <div className="history-date-range"><label>从<input type="date" value={params.get('from') ?? ''} onChange={e => update('from', e.target.value)} /></label><label>至<input type="date" value={params.get('to') ?? ''} onChange={e => update('to', e.target.value)} /></label></div>}</div>
      <p className="muted">{unknown ? '未知日期独立展示，不归入最近记录。' : '按实际观看时间排列；年、月和范围保留原精度。'}</p>
      <HistoryTimeline filters={{time: unknown ? 'unknown' : 'known', from: params.get('from') || undefined, to: params.get('to') || undefined}} />
    </>}
  </div>
}
