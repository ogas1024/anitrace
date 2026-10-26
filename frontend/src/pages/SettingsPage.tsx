import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { requestJson } from '../api/client'
import { useAuth } from '../auth'
import { syncBangumi, getOperation } from '../api/collections'
import { syncEmby } from '../api/media'
import { integrationsQuery } from '../api/integrations'

interface Preferences {show_ratings: boolean}
export function SettingsPage() {
  useEffect(() => { document.title = '设置 · AniTrace' }, [])
  const auth = useAuth()
  const client = useQueryClient()
  const connections = useQuery(integrationsQuery)
  const [error, setError] = useState('')
  const [operationId, setOperationId] = useState<string | null>(null)
  const embySync = useMutation({mutationFn: syncEmby, onSuccess: operation => {setOperationId(operation.id); void client.invalidateQueries({queryKey: ['integrations']})}, retry: false})
  const sync = useMutation({mutationFn: syncBangumi, onSuccess: operation => { setOperationId(operation.id); void client.invalidateQueries({queryKey: ['integrations']}) }, retry: false})
  const operation = useQuery({queryKey: ['sync-operation', operationId], enabled: Boolean(operationId), queryFn: ({signal}) => getOperation(operationId!, signal), retry: false, refetchInterval: query => query.state.data?.state === 'succeeded' || query.state.data?.state === 'failed' || query.state.dataUpdateCount >= 60 ? false : 1000})
  useEffect(() => {
    if (operation.data?.state === 'succeeded' || operation.data?.state === 'failed') {
      for (const key of ['integrations', 'catalog', 'work', 'recommendations']) void client.invalidateQueries({queryKey: [key]})
    }
  }, [operation.data?.state, client])
  const [loggingOut, setLoggingOut] = useState(false)
  const preferences = useQuery({queryKey: ['preferences'], queryFn: ({signal}) => requestJson<Preferences>('/preferences', {signal}), retry: false})
  const update = useMutation({mutationFn: (show_ratings: boolean) => requestJson<Preferences>('/preferences', {method: 'PATCH', body: JSON.stringify({show_ratings})}),
    onSuccess: value => client.setQueryData(['preferences'], value), retry: false})
  return <div className="settings-page content-width"><div className="library-heading"><h1>设置</h1></div>
    <section><h2>作品展示</h2><label className="preference-row"><span>显示评分与排名</span><input type="checkbox" checked={preferences.data?.show_ratings ?? false} disabled={!preferences.data || update.isPending} onChange={event => update.mutate(event.target.checked)} /></label>
      {(preferences.error || update.error) && <p className="notice error" role="alert">{(preferences.error ?? update.error)?.message}</p>}
    </section>
    <section><h2>服务连接</h2>{connections.isPending ? <p role="status">正在读取…</p> : connections.isError ? <p role="alert">{connections.error.message}</p> : <div className="connection-statuses">{connections.data.map(item => <div key={item.provider}><span>{item.provider === 'bangumi' ? 'Bangumi' : 'Emby'}</span><span className="muted">{item.state === 'not_configured' ? '未配置' : item.state === 'ready' ? '已连接' : item.state === 'syncing' ? '正在刷新' : item.error_code === 'NOT_CONNECTED' ? '尚未连接' : '连接异常'}</span>{item.last_success_at && <small>最近同步 {new Date(item.last_success_at).toLocaleString()}</small>}</div>)}</div>}
      <button className="button secondary" disabled={sync.isPending || connections.data?.find(item => item.provider === 'bangumi')?.state === 'syncing' || !connections.data?.find(item => item.provider === 'bangumi')?.configured} onClick={() => sync.mutate()}>刷新 Bangumi 收藏</button>
      <button className="button secondary" disabled={embySync.isPending || connections.data?.find(item => item.provider === 'emby')?.state === 'syncing' || !connections.data?.find(item => item.provider === 'emby')?.configured} onClick={() => embySync.mutate()}>刷新 Emby 入库状态</button>
      {embySync.error && <p className="notice error" role="alert">{embySync.error.message}</p>}
      {operation.data && <p role="status">{operation.data.state === 'succeeded' ? '刷新已完成，请查看对应收藏或入库结果。' : operation.data.state === 'failed' ? operation.data.error?.message ?? '刷新未完成，保留上次收藏。' : '正在刷新…'}</p>}
      {(sync.error || operation.error) && <p className="notice error" role="alert">{(sync.error ?? operation.error)?.message}</p>}
      <p className="subtle">JSON 导出将在后续阶段开放。</p>
    </section>
    <section><h2>登录</h2><button className="button secondary" disabled={loggingOut} onClick={async () => {
      if (loggingOut) return
      setLoggingOut(true); setError('')
      try { await auth.signOut() } catch (reason) { setError(reason instanceof Error ? reason.message : '退出未完成，请重试。') } finally { setLoggingOut(false) }
    }}>{loggingOut ? '正在退出…' : '退出登录'}</button>{error && <p className="notice error" role="alert">{error}</p>}</section>
  </div>
}
