import { Button } from '../components/ui/Button'
import { useQuery } from '@tanstack/react-query'
import { useEffect } from 'react'
import { Icon } from '../components/Icon'
import { integrationsQuery } from '../api/integrations'
export function ConnectionPage() {
  useEffect(() => { document.title = '我的收藏 · AniTrace' }, [])
  const query = useQuery(integrationsQuery)
  return <div className="connection-page content-width">
    <div className="library-heading"><h1>我的收藏</h1></div>
    <section className="connection-empty"><Icon name="library" size={42} /><h2>收藏连接尚未完成</h2>
      <p className="muted">登录已就绪。Bangumi 收藏同步与搜索将在下一阶段接入。</p>
      {query.isPending ? <p role="status">正在读取连接状态…</p> : query.isError ? <p className="notice error" role="alert">{query.error.message}<Button variant="link" className="text-button" onClick={() => void query.refetch()}>重试</Button></p>
        : <div className="connection-statuses">{query.data.map(item => <div key={item.provider}><span>{item.provider === 'bangumi' ? 'Bangumi' : 'Emby'}</span><span className="muted">{item.configured ? '尚未连接' : '未配置'}</span></div>)}</div>}
    </section>
  </div>
}
