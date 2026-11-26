import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { requestJson } from '../api/client'
import { integrationsQuery } from '../api/integrations'
import { isDemoMode } from '../api/mode'
import { preferencesQuery, type Preferences } from '../api/preferences'
import { useAuth } from '../auth'
import { AccountSettings } from '../components/AccountSettings'
import { EmbyWatchingSettings } from '../components/EmbyWatching'
import { HistoryImport } from '../components/HistoryImport'
import { readScoresPreference, writeScoresPreference } from '../components/libraryPresentation'
import { TmdbTask } from '../components/AssociationTask'
import { MediaLinker } from '../components/MediaLinker'
import { ServiceSettings } from '../components/ServiceSettings'
import { SettingsLayout } from '../components/SettingsLayout'
import { Button } from '../components/ui/Button'
import { Switch } from '../components/ui/Switch'

function Ratings({checked, disabled, onChange}: {checked: boolean; disabled?: boolean; onChange: (value: boolean) => void}) {
  return <label className="preference-row"><span>显示评分与排名<small>在收藏和作品详情中显示 Bangumi 站点评分。</small></span>
    <Switch aria-label="显示评分与排名" checked={checked} disabled={disabled} onCheckedChange={onChange} />
  </label>
}

function Appearance() {
  const client = useQueryClient()
  const preferences = useQuery(preferencesQuery)
  const update = useMutation({
    mutationFn: (show_ratings: boolean) => requestJson<Preferences>('/preferences', {method: 'PATCH', body: JSON.stringify({show_ratings})}),
    onSuccess: value => client.setQueryData(preferencesQuery.queryKey, value), retry: false,
  })
  return <>
    <Ratings checked={preferences.data?.show_ratings ?? false} disabled={!preferences.data || update.isPending} onChange={update.mutate} />
    {(preferences.error || update.error) && <p className="notice error" role="alert">{(preferences.error ?? update.error)?.message}</p>}
  </>
}

function MediaSettings() {
  const connections = useQuery(integrationsQuery)
  return <>
    <MediaLinker configured={connections.data?.find(item => item.provider === 'emby')?.configured ?? false} />
    <TmdbTask />
    <EmbyWatchingSettings />
  </>
}

function DataSettings() {
  const download = useMutation({
    retry: false,
    mutationFn: async () => {
      const data = await requestJson<unknown>('/export')
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], {type: 'application/json'}))
      const link = document.createElement('a')
      link.href = url
      link.download = 'anitrace-export-' + new Date().toISOString().slice(0, 10) + '.json'
      document.body.append(link)
      link.click()
      link.remove()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    },
  })
  return <>
    <HistoryImport />
    <section><h3>数据导出</h3><p className="subtle">保存收藏、观看经历、当前资源、媒体关联和展示偏好。</p>
      <Button variant="secondary" disabled={download.isPending} onClick={() => download.mutate()}>{download.isPending ? '正在导出…' : '导出 JSON'}</Button>
      {download.isSuccess && <p role="status">导出已生成，请查看浏览器下载。</p>}
      {download.error && <p className="notice error" role="alert">{download.error.message}</p>}
    </section>
  </>
}

function Account() {
  const auth = useAuth()
  const logout = useMutation({mutationFn: auth.signOut, retry: false})
  return <>
    <AccountSettings />
    <div className="settings-session"><span>当前会话</span>
      <Button variant="secondary" disabled={logout.isPending} onClick={() => logout.mutate()}>{logout.isPending ? '正在退出…' : '退出登录'}</Button>
    </div>
    {logout.error && <p className="notice error" role="alert">{logout.error.message}</p>}
  </>
}

function DemoSettings() {
  const [ratings, setRatings] = useState(readScoresPreference)
  return <SettingsLayout sections={[
    {id: 'appearance', title: '作品展示', icon: 'grid', content: <>
      <Ratings checked={ratings} onChange={value => {setRatings(value); writeScoresPreference(value)}} />
      <p className="subtle">本地示范的评分偏好只保存在这个浏览器。</p>
    </>},
    {id: 'connections', title: '服务连接', icon: 'link', content: <>
      <p className="subtle">当前为本地示范。</p>
      {['Bangumi', 'Emby'].map(name => <div className="settings-session" key={name}><strong>{name}</strong><span>未连接</span></div>)}
    </>},
  ]} />
}

export function SettingsPage() {
  return isDemoMode ? <DemoSettings /> : <SettingsLayout sections={[
    {id: 'connections', title: '服务连接', icon: 'link', content: <ServiceSettings />},
    {id: 'media', title: '媒体联动', icon: 'media', content: <MediaSettings />},
    {id: 'data', title: '观看资料', icon: 'archive', content: <DataSettings />},
    {id: 'appearance', title: '作品展示', icon: 'grid', content: <Appearance />},
    {id: 'account', title: '本地账号', icon: 'account', content: <Account />},
  ]} />
}
