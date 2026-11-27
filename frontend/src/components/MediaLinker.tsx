import { DisclosureSummary } from './ui/DisclosureSummary'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { applyLinks, latestLinkJob } from '../api/media'
import { Button } from './ui/Button'
import { Select } from './ui/Select'
import { Icon } from './Icon'

import { useAssociationJobs, Schedule, runTask } from './AssociationTask'

const errors: Record<string, string> = {
  RANGE_CONFLICT: '与其它作品的关联范围重叠，需要人工核对',
  BUDGET_EXCEEDED: '读取超时', TOO_MANY_CANDIDATES: '候选过多，需要缩小搜索范围',
  BUSY: '正在同步，请稍后重试', NOT_CONFIGURED: '尚未配置用于核对的服务连接',
}

export function MediaLinker({configured}: {configured: boolean}) {
  const cache = useQueryClient()
  const [open, setOpen] = useState(false)
  const jobs = useAssociationJobs()
  const schedule = jobs.data?.find(row => row.kind === 'emby')
  const latest = useQuery({queryKey: ['media-link-job'], queryFn: ({signal}) => latestLinkJob(signal),
    enabled: open && configured, retry: false,
    refetchInterval: query => schedule?.state === 'running' || ['queued', 'running'].includes(query.state.data?.state ?? '') ? 1000 : false})
  const job = latest.data
  const preview = job?.preview
  const active = schedule?.state === 'running' || job?.state === 'queued' || job?.state === 'running'
  const [choices, setChoices] = useState<Record<string, string>>({})
  const load = useMutation({mutationFn: () => runTask('emby'), retry: false, onSuccess: () => {
    void cache.invalidateQueries({queryKey: ['association-jobs']}); setChoices({}); save.reset()
    for (const key of ['work', 'catalog', 'recommendations', 'emby-watch-items', 'integrations', 'media-link-job']) void cache.invalidateQueries({queryKey: [key]})
  }})
  const save = useMutation({mutationFn: () => applyLinks(preview!.preview_id,
    Object.entries(choices).filter(([, id]) => id).map(([work_id, item_id]) => ({work_id, item_id}))),
    retry: false, onSuccess: () => {
      for (const key of ['work', 'catalog', 'recommendations', 'emby-watch-items', 'integrations', 'media-link-job']) void cache.invalidateQueries({queryKey: [key]})
    }})
  useEffect(() => {
    if (job?.state === 'succeeded') for (const key of ['work', 'catalog', 'recommendations', 'emby-watch-items', 'integrations'])
      void cache.invalidateQueries({queryKey: [key]})
  }, [cache, job?.id, job?.state])
  useEffect(() => {
    if (schedule?.succeeded_at) void cache.invalidateQueries({queryKey: ['media-link-job']})
  }, [cache, schedule?.succeeded_at])
  const count = Object.values(choices).filter(Boolean).length
  const busy = load.isPending || save.isPending || active
  return <details className="emby-disclosure media-linker" onToggle={event => setOpen(event.currentTarget.open)}>
    <DisclosureSummary><Icon name="link" /><span><strong>自动关联媒体</strong><small>按天发现入库资源，优先使用 TMDB 身份</small></span></DisclosureSummary>
    {open && <div className="emby-disclosure-body">
      {schedule && <Schedule job={schedule} />}
      {jobs.error && <p role="alert">{jobs.error.message}</p>}
      <div className="emby-actions"><Button variant="secondary" disabled={!configured || busy} onClick={() => load.mutate()}>{active || load.isPending ? '正在扫描并关联…' : job ? '重新扫描媒体库' : '扫描媒体库并自动关联'}</Button></div>
      {active && job && <p role="status">{job.phase === 'inventory' ? '正在读取 Emby 媒体清单…' : job.phase === 'matching' ? `正在匹配媒体库：${job.media_scanned} / ${job.media_total ?? '…'} 项` : job.phase === 'confirming' ? '正在完成关联…' : `正在核验收藏对应：${job.works_checked} / ${job.works_total} 部`}。离开或刷新页面不影响任务。</p>}
      {job?.error && <p className="notice error" role="alert">{job.error.message} 已有关系保留；可重新扫描。</p>}
      {latest.error && <p className="notice error" role="alert">任务状态暂时无法读取，请刷新后确认。</p>}
      {!configured && <p className="subtle">先配置 Emby 连接，再查找媒体。</p>}
      {load.error && <p className="notice error" role="alert">{load.error.message} 当前选择已保留。</p>}
      {preview && <>
        <p role="status">已扫描 {job?.media_total} 个媒体项，涉及收藏 {preview.items.length} 部，自动关联 {preview.linked} 部，需确认 {preview.items.filter(row => !row.linked && !row.error_code).length} 部，读取失败 {preview.items.filter(row => !row.linked && row.error_code).length} 部。自动关联已更新入库状态；不会自动导入观看历史。</p>
        {!preview.items.length && <p role="status">本次媒体清单中没有待关联的收藏。</p>}
        <ul className="media-link-suggestions">{preview.items.map(row => <li key={row.work_id}>
          <div className="media-link-heading"><Link to={`/subjects/${row.work_id}`}>{row.title}</Link><small className="subtle">{row.air_date ?? '放送日期未知'}</small></div>
          {row.linked ? <p className="media-link-confirmed"><Icon name="check" />已关联：{row.linked_label}</p>
            : row.error_code ? <p className="notice error" role="alert">{errors[row.error_code] ?? '读取未完成'}，仍未关联；可重新扫描或进入作品手动搜索。</p>
            : !row.candidates.length ? <p className="subtle">未找到名称一致的候选，仍未关联；可进入作品改名搜索。这不代表未入库。</p>
            : <><Select aria-label={`为《${row.title}》选择媒体`} value={choices[row.work_id] ?? ''} disabled={busy || save.isSuccess || !job?.can_apply}
              options={[{value: '', label: `暂不关联 · ${row.candidates.length} 个候选`}, ...row.candidates.map(c => ({value: c.item_id,
                label: `${c.name} · ${c.kind === 'movie' ? '电影' : `第 ${c.season_number} 季`}${c.year ? ` · ${c.year}` : ''}${c.tmdb_id ? ` · TMDB ${c.tmdb_id}` : ''}`}))]}
              onValueChange={id => {setChoices(old => ({...old, [row.work_id]: id})); save.reset()}} />
              <small className="subtle">核对年份与分部范围。需要拆季／限定集数时，进入作品关联。</small></>}
        </li>)}</ul>
        {preview.items.some(row => !row.linked && row.candidates.length) && <Button variant="secondary" disabled={!count || busy || save.isSuccess || !job?.can_apply} onClick={() => save.mutate()}>{save.isPending ? '正在核对并保存…' : `保存所选 ${count} 部关联`}</Button>}
      </>}
      {preview?.items.some(row => !row.linked && row.candidates.length > 0) && !job?.can_apply && <p className="subtle">关联建议已过期，请重新扫描媒体库。</p>}
      {save.error && <p className="notice error" role="alert">{save.error.message} 选择已保留；可用相同选择重试核对，或重新查找。</p>}
      {save.isSuccess && <p role="status">已保存 {save.data.linked} 部关联。可到<Link className="text-button" to="/settings?section=connections">服务连接</Link>刷新 Emby 入库状态。旧观看记录仍需核对章节。</p>}
    </div>}
  </details>
}
