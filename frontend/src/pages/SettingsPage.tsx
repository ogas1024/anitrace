import { ConnectionSettings } from "../components/ConnectionSettings"
import { AccountSettings } from "../components/AccountSettings"
import { Button } from '../components/ui/Button'
import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { requestJson } from '../api/client'
import { useAuth } from '../auth'
import { syncBangumi, getOperation } from '../api/collections'
import { isDemoMode } from '../api/mode'
import { mediaSummary, syncEmby } from '../api/media'
import { integrationsQuery } from '../api/integrations'
import { readScoresPreference, writeScoresPreference } from '../components/libraryPresentation'

import { Switch } from '../components/ui/Switch'
import { HistoryImport } from '../components/HistoryImport'
import { EmbyWatchingSettings } from '../components/EmbyWatching'
import { MediaLinker } from '../components/MediaLinker'

interface Preferences {show_ratings: boolean}

function SettingsHeading() {
  useEffect(() => { document.title = '设置 · AniTrace' }, [])
  return <div className="library-heading"><div><p className="library-eyebrow">偏好与连接</p><h1>设置</h1></div></div>
}

function DemoSettingsPage() {
  const [showRatings, setShowRatings] = useState(readScoresPreference)
  return <div className="settings-page content-width">
    <SettingsHeading />
    <p className="library-demo-note">本地示范 · 评分偏好只保存在这台浏览器，不会同步到 Bangumi。</p>
    <section>
      <h2>作品展示</h2>
      <label className="preference-row"><span>显示评分与排名</span>
        <Switch checked={showRatings} onCheckedChange={checked => {
          setShowRatings(checked)
          writeScoresPreference(checked)
        }} />
      </label>
    </section>
    <section>
      <h2>服务连接</h2>
      <div className="connection-statuses">
        <div><span>Bangumi</span><span className="muted">本地示范</span></div>
        <div><span>Emby</span><span className="muted">未连接</span></div>
      </div>
      <p className="subtle">正式入口才会显示同步时间、手动刷新、导出和退出。</p>
    </section>
  </div>
}

function ProductionSettingsPage() {
  const auth = useAuth()
  const client = useQueryClient()
  const connections = useQuery(integrationsQuery)
  const [error, setError] = useState('')
  const [operationId, setOperationId] = useState<string | null>(null)
  const polls = useRef(0)
  const embySync = useMutation({mutationFn: syncEmby, onSuccess: operation => {polls.current = 0; setOperationId(operation.id); void client.invalidateQueries({queryKey: ['integrations']})}, retry: false})
  const sync = useMutation({mutationFn: syncBangumi, onSuccess: operation => { polls.current = 0; setOperationId(operation.id); void client.invalidateQueries({queryKey: ['integrations']}) }, retry: false})
  const operation = useQuery({queryKey: ['sync-operation', operationId], enabled: Boolean(operationId), queryFn: async ({signal}) => {polls.current++; return getOperation(operationId!, signal)}, retry: false, refetchInterval: query => query.state.data?.state === 'succeeded' || query.state.data?.state === 'failed' || polls.current >= 60 ? false : 1000})
  useEffect(() => {
    if (operation.data?.state === 'succeeded' || operation.data?.state === 'failed') {
      for (const key of ['integrations', 'catalog', 'work', 'recommendations', 'watching', 'viewings', 'timeline', 'episodes']) void client.invalidateQueries({queryKey: [key]})
    }
  }, [operation.data?.state, client])
  const [loggingOut, setLoggingOut] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [exportError, setExportError] = useState('')
  const [exported, setExported] = useState(false)
  const preferences = useQuery({queryKey: ['preferences'], queryFn: ({signal}) => requestJson<Preferences>('/preferences', {signal}), retry: false})
  const update = useMutation({mutationFn: (show_ratings: boolean) => requestJson<Preferences>('/preferences', {method: 'PATCH', body: JSON.stringify({show_ratings})}),
    onSuccess: value => client.setQueryData(['preferences'], value), retry: false})
  return <div className="settings-page content-width"><SettingsHeading />
    <section><h2>作品展示</h2><label className="preference-row"><span>显示评分与排名</span><Switch checked={preferences.data?.show_ratings ?? false} disabled={!preferences.data || update.isPending} onCheckedChange={checked => update.mutate(checked)} /></label>
      {(preferences.error || update.error) && <p className="notice error" role="alert">{(preferences.error ?? update.error)?.message}</p>}
    </section>
    <section><h2>服务连接</h2>{connections.isPending ? <p role="status">正在读取…</p> : connections.isError ? <p role="alert">{connections.error.message}</p> : <div className="connection-statuses">{connections.data.map(item => <div key={item.provider}><span>{item.provider === 'bangumi' ? 'Bangumi' : 'Emby'}</span><span className="muted">{item.error_code === 'SYNC_REQUIRED' ? '待同步' : item.state === 'not_configured' ? '未配置' : item.state === 'ready' ? '已连接' : item.state === 'syncing' ? '正在刷新' : item.error_code === 'NOT_CONNECTED' ? '尚未连接' : '连接异常'}</span>{item.last_success_at && <small>最近同步 {new Date(item.last_success_at).toLocaleString()}</small>}</div>)}</div>}
      <Button variant="secondary" className="button secondary" disabled={sync.isPending || connections.data?.find(item => item.provider === 'bangumi')?.state === 'syncing' || !connections.data?.find(item => item.provider === 'bangumi')?.configured} onClick={() => sync.mutate()}>刷新 Bangumi 收藏</Button>
      <Button variant="secondary" className="button secondary" disabled={embySync.isPending || connections.data?.find(item => item.provider === 'emby')?.state === 'syncing' || !connections.data?.find(item => item.provider === 'emby')?.configured} onClick={() => embySync.mutate()}>刷新 Emby 入库状态</Button>
      {embySync.error && <p className="notice error" role="alert">{embySync.error.message}</p>}
      {operation.data && <p role="status">{['succeeded', 'failed'].includes(operation.data.state) && operation.data.kind === 'emby_sync' ? mediaSummary(operation.data) : operation.data.state === 'succeeded' ? '收藏刷新已完成。' : operation.data.state === 'failed' ? operation.data.error?.message ?? '刷新未完成，保留上次收藏。' : polls.current >= 60 ? '刷新仍在进行，请稍后重新打开设置查看。' : '正在刷新…'}</p>}
      {(sync.error || operation.error) && <p className="notice error" role="alert">{(sync.error ?? operation.error)?.message}</p>}
      <ConnectionSettings />
      <MediaLinker configured={connections.data?.find(item => item.provider === 'emby')?.configured ?? false} />
    </section>
    <HistoryImport />
    <EmbyWatchingSettings />
    <section><h2>数据导出</h2><p className="subtle">保存收藏、观看经历、当前资源、媒体关联和展示偏好。</p>
      <Button variant="secondary" className="button secondary" disabled={exporting} onClick={async () => {
        if (exporting) return
        setExporting(true); setExportError(''); setExported(false)
        try {
          const data = await requestJson<unknown>('/export')
          const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], {type: 'application/json'}))
          const link = document.createElement('a')
          link.href = url; link.download = `anitrace-export-${new Date().toISOString().slice(0, 10)}.json`
          document.body.append(link); link.click(); link.remove()
          window.setTimeout(() => URL.revokeObjectURL(url), 1000)
          setExported(true)
        } catch (reason) { setExportError(reason instanceof Error ? reason.message : '导出未完成，请重试。') }
        finally { setExporting(false) }
      }}>{exporting ? '正在导出…' : '导出 JSON'}</Button>
      {exported && <p role="status">导出已生成，请查看浏览器下载。</p>}
      {exportError && <p className="notice error" role="alert">{exportError}</p>}
    </section>
    <section><h2>登录</h2><AccountSettings /><Button variant="secondary" className="button secondary" disabled={loggingOut} onClick={async () => {
      if (loggingOut) return
      setLoggingOut(true); setError('')
      try { await auth.signOut() } catch (reason) { setError(reason instanceof Error ? reason.message : '退出未完成，请重试。') } finally { setLoggingOut(false) }
    }}>{loggingOut ? '正在退出…' : '退出登录'}</Button>{error && <p className="notice error" role="alert">{error}</p>}</section>
  </div>
}

export function SettingsPage() {
  return isDemoMode ? <DemoSettingsPage /> : <ProductionSettingsPage />
}
