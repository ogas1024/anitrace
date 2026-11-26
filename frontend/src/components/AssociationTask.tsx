import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { requestJson } from '../api/client'
import { setWorkTmdb } from '../api/works'
import { Button } from './ui/Button'
import { Input } from './ui/Input'
import { Switch } from './ui/Switch'
import { DisclosureSummary } from './ui/DisclosureSummary'
import { Icon } from './Icon'

type Kind = 'emby' | 'tmdb'
type Job = {kind: Kind; interval_days: number; state: 'idle' | 'running' | 'failed' | 'succeeded'
  succeeded_at: string | null; message: string | null; search_enabled: boolean; configured: boolean}
type Suggestions = {work_id: string; title: string; choices: {target: string; title: string; date: string | null}[]}[]

export function useAssociationJobs() {
  return useQuery({queryKey: ['association-jobs'], queryFn: ({signal}) => requestJson<Job[]>('/association-jobs', {signal}),
    refetchInterval: query => query.state.data?.some(job => job.state === 'running') ? 1000 : false})
}

export function runTask(kind: Kind) {
  return requestJson<Job>('/association-jobs/' + kind + '/run', {method: 'POST', body: '{}'})
}

export function Schedule({job}: {job: Job}) {
  const cache = useQueryClient()
  const [days, setDays] = useState<string | null>(null)
  const update = useMutation({mutationFn: (values: {interval_days: number; search_enabled?: boolean}) =>
    requestJson<Job>('/association-jobs/' + job.kind, {method: 'PUT', body: JSON.stringify(values)}),
    onSuccess: value => {
      cache.setQueryData<Job[]>(['association-jobs'], rows => rows?.map(row => row.kind === value.kind ? value : row))
      setDays(null)
    }})
  return <>
    <form className="association-interval" onSubmit={event => {event.preventDefault(); update.mutate({interval_days: Number(days)})}}>
      <label>运行间隔 <Input className="w-20" type="number" aria-label="运行间隔（天）" value={days ?? job.interval_days}
        min={1} max={365} step={1} required disabled={update.isPending} onChange={event => setDays(event.target.value)} /> 天</label>
      {days !== null && <Button type="submit" variant="secondary" disabled={update.isPending}>保存间隔</Button>}
    </form>
    {job.kind === 'tmdb' && <label className="preference-row"><span>使用 TMDB 官方搜索
      <small>{job.configured ? '公开映射缺失时按名称查找。' : '部署配置 TMDB 读取凭据后可开启。'}</small></span>
      <Switch checked={job.search_enabled} disabled={update.isPending || !job.configured}
        onCheckedChange={search_enabled => update.mutate({interval_days: job.interval_days, search_enabled})} /></label>}
    {job.succeeded_at && <p className="subtle">上次完成 {new Date(job.succeeded_at).toLocaleString('zh-CN', {hour12: false})}</p>}
    {job.message && <p role={job.state === 'failed' ? 'alert' : 'status'}>{job.message}</p>}
    {update.error && <p className="notice error" role="alert">{update.error.message}</p>}
  </>
}

export function TmdbTask() {
  const cache = useQueryClient()
  const jobs = useAssociationJobs()
  const job = jobs.data?.find(row => row.kind === 'tmdb')
  const [open, setOpen] = useState(false)
  const options = useQuery({queryKey: ['tmdb-suggestions', job?.succeeded_at], enabled: open,
    queryFn: ({signal}) => requestJson<Suggestions>('/association-jobs/tmdb/suggestions', {signal})})
  const run = useMutation({mutationFn: () => runTask('tmdb'), onSuccess: () => cache.invalidateQueries({queryKey: ['association-jobs']})})
  const choose = useMutation({mutationFn: ({id, target}: {id: string; target: string}) =>
    setWorkTmdb(id, 'https://www.themoviedb.org/' + target), onSuccess: () => {
      void cache.invalidateQueries({queryKey: ['tmdb-suggestions']})
      void cache.invalidateQueries({queryKey: ['work']})
    }})
  const running = run.isPending || job?.state === 'running'
  return <details className="emby-disclosure" onToggle={event => setOpen(event.currentTarget.open)}>
    <DisclosureSummary><Icon name="link" /><span><strong>补全 TMDB 链接</strong><small>自动核对收藏的电影与剧集</small></span></DisclosureSummary>
    {open && <div className="emby-disclosure-body">
      {job && <Schedule job={job} />}
      <Button variant="secondary" disabled={!job || running} onClick={() => run.mutate()}>{running ? '正在核对…' : '立即补全链接'}</Button>
      {options.data?.map(work => <div key={work.work_id}><Link to={'/subjects/' + work.work_id}>{work.title}</Link>
        {work.choices.map(choice => <Button key={choice.target} variant="secondary" disabled={choose.isPending}
          onClick={() => choose.mutate({id: work.work_id, target: choice.target})}>{choice.title} · {choice.target} {choice.date}</Button>)}</div>)}
      {(jobs.error || run.error || choose.error || options.error) && <p role="alert">{(jobs.error || run.error || choose.error || options.error)?.message}</p>}
    </div>}
  </details>
}
