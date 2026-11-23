import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { getOperation, syncBangumi } from '../api/collections'
import { integrationsQuery, type IntegrationStatus } from '../api/integrations'
import { mediaSummary, syncEmby } from '../api/media'
import { ConnectionSettings } from './ConnectionSettings'
import { Icon } from './Icon'
import { Button } from './ui/Button'

function connectionState(item: IntegrationStatus) {
  if (item.state === 'syncing') return '正在刷新'
  if (item.error_code === 'SYNC_REQUIRED') return '待同步'
  if (item.state === 'not_configured') return '未配置'
  if (item.state === 'ready') return '已连接'
  return item.error_code === 'NOT_CONNECTED' ? '尚未连接' : '连接异常'
}

function Service({provider, item}: {provider: IntegrationStatus['provider']; item?: IntegrationStatus}) {
  const client = useQueryClient()
  const bangumi = provider === 'bangumi'
  const name = bangumi ? 'Bangumi' : 'Emby'
  const [operationId, setOperationId] = useState<string | null>(null)
  const polls = useRef(0)
  const sync = useMutation({
    mutationFn: bangumi ? syncBangumi : syncEmby, retry: false,
    onSuccess: operation => {
      polls.current = 0
      setOperationId(operation.id)
      void client.invalidateQueries({queryKey: ['integrations']})
    },
  })
  const operation = useQuery({
    queryKey: ['sync-operation', operationId], enabled: Boolean(operationId), retry: false,
    queryFn: ({signal}) => { polls.current++; return getOperation(operationId!, signal) },
    refetchInterval: query => ['succeeded', 'failed'].includes(query.state.data?.state ?? '') || polls.current >= 60 ? false : 1000,
  })
  const result = operation.data
  const finished = result?.state === 'succeeded' || result?.state === 'failed'
  useEffect(() => {
    if (finished) {
      for (const key of ['integrations', 'catalog', 'work', 'recommendations', 'watching', 'viewings', 'timeline', 'episodes'])
        void client.invalidateQueries({queryKey: [key]})
    }
  }, [client, finished, operationId])
  const pending = sync.isPending || (operationId !== null && !finished && !operation.error && polls.current < 60)
  const label = bangumi ? '刷新 Bangumi 收藏' : '刷新 Emby 入库状态'
  return <section className="settings-service">
    <div className="service-heading">
      <span className={'service-icon ' + provider}><Icon name={bangumi ? 'library' : 'media'} size={24} /></span>
      <div><h3>{name}</h3><p>{bangumi ? '动画收藏与章节进度' : '媒体库与入库状态'}</p></div>
      <span className="service-state" data-state={item?.state}>{item ? connectionState(item) : '状态未知'}</span>
    </div>
    <div className="service-sync">
      <div><small>最近同步</small>{item?.last_success_at
        ? <time dateTime={item.last_success_at}>{new Date(item.last_success_at).toLocaleString('zh-CN', {dateStyle: 'medium', timeStyle: 'short'})}</time>
        : <span>{item ? '尚无成功记录' : '未知'}</span>}</div>
      <Button variant="secondary" size="sm" aria-label={label} disabled={pending || item?.state === 'syncing' || !item?.configured}
        onClick={() => sync.mutate()}><Icon name="refresh" size={16} />{pending ? '正在刷新…' : bangumi ? '刷新收藏' : '刷新入库状态'}</Button>
    </div>
    {result && <p role="status">{finished && !bangumi ? mediaSummary(result)
      : result.state === 'succeeded' ? '收藏刷新已完成。'
      : result.state === 'failed' ? result.error?.message ?? '刷新未完成，保留上次收藏。'
      : polls.current >= 60 ? '刷新仍在进行，请稍后重新打开设置查看。' : '正在刷新…'}</p>}
    {(sync.error || operation.error) && <p className="notice error" role="alert">{(sync.error ?? operation.error)?.message}</p>}
    <ConnectionSettings provider={provider} />
  </section>
}

export function ServiceSettings() {
  const query = useQuery(integrationsQuery)
  return <>
    {query.isPending && <p role="status">正在读取服务连接…</p>}
    {query.error && <p role="alert" className="notice error">{query.error.message}</p>}
    {(['bangumi', 'emby'] as const).map(provider => <Service key={provider} provider={provider} item={query.data?.find(item => item.provider === provider)} />)}
  </>
}
