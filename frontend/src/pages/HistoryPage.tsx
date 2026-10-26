import { useEffect } from 'react'
import { Link } from 'react-router-dom'
import { Icon } from '../components/Icon'

export function HistoryPage() {
  useEffect(() => { document.title = '观看记录 · AniTrace' }, [])
  return <div className="library-page content-width">
    <div className="library-heading">
      <div>
        <p className="library-eyebrow">足迹与时间线</p>
        <h1 tabIndex={-1}>观看记录</h1>
      </div>
    </div>
    <div className="library-empty">
      <Icon name="history" size={34} />
      <h2>时间线还在准备中</h2>
      <p>以后可以在这里补录、查看足迹和作品历史。现在请先到收藏里继续管理在看、想看和看过。</p>
      <Link className="button secondary" to="/library/watching">回到在看</Link>
    </div>
  </div>
}
