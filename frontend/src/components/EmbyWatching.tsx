import { DisclosureSummary } from './ui/DisclosureSummary'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from '../api/embyWatching'
import { getEpisodes } from '../api/history'
import { Button } from './ui/Button'
import { Switch } from './ui/Switch'
import { Select } from './ui/Select'
import { Checkbox } from './ui/Checkbox'
import { Field, FieldLabel, FieldGroup } from './ui/Field'
import { timeLabel } from './historyPresentation'
import { Icon } from './Icon'

const reasons: Record<string, string> = {insufficient_evidence: '播放信息不足，尚不能确认完整看过', summary_only: 'Emby 标记为已看，完成时间未知',
  possible_duplicate: '可能已经手动记过，可关联已有记录', mapping_required: '先在作品详情确认媒体对应', source_unavailable: '媒体暂时无法核对',
  run_ambiguous: '无法确定属于哪次观看，可先独立记下', restart_review: '采集中断，需核对是否完整看过', collection_disabled: '采集已关闭'}
function useRefresh() {
  const cache = useQueryClient()
  return () => {for (const key of ['emby-watching', 'emby-evidence', 'emby-mappings', 'watching', 'viewings', 'timeline', 'history-calendar', 'episodes']) void cache.invalidateQueries({queryKey: [key]})}
}

function EvidenceRow({row, visible}: {row: api.EmbyEvidence; visible: boolean}) {
  const [linking, setLinking] = useState(false), [selected, setSelected] = useState<string[]>([])
  const refresh = useRefresh()
  const records = useQuery({queryKey: ['emby-evidence-records', row.id], enabled: visible && linking, queryFn: ({signal}) => api.evidenceRecords(row.id, signal), retry: false})
  const resolve = useMutation({mutationFn: (action: 'confirm' | 'ignore' | 'link') => api.resolveEvidence(row, action, action === 'link' ? selected : []), retry: false, onSuccess: refresh})
  return <li className="emby-evidence-row"><div><strong>{row.title || '待核对的播放记录'}</strong>
    <p className="subtle">{reasons[row.reason] ?? '请核对本次观看'}{row.episode_ids.length > 1 ? ' · 合并集文件' : ''}</p>
    {row.work_id && <Link className="text-button" to={`/subjects/${row.work_id}`}>查看作品</Link>}</div>
    <div className="emby-actions"><Button variant="secondary" disabled={resolve.isPending || row.reason === 'mapping_required'} onClick={() => resolve.mutate('confirm')}>确认完整看过 · 日期未知</Button>
      <Button variant="link" disabled={resolve.isPending} onClick={() => setLinking(!linking)}>关联已有记录</Button>
      <Button variant="link" disabled={resolve.isPending} onClick={() => resolve.mutate('ignore')}>忽略</Button></div>
    {linking && <FieldGroup>{records.isPending ? <p role="status">正在读取已有记录…</p> : records.error ? <p role="alert">{records.error.message}</p> : <>
      {!records.data?.length && <p className="subtle">没有可关联的相同章节记录；可先在作品中补录或修正。</p>}
      {records.data?.map(record => <label className="emby-check" key={record.id}><Checkbox checked={selected.includes(record.id)} disabled={resolve.isPending} onCheckedChange={checked => setSelected(checked ? [...selected, record.id] : selected.filter(id => id !== record.id))} />
        <span>{record.kind === 'work_completed' ? '整部看完' : '单集看完'} · {timeLabel(record.watch_time)}</span></label>)}
      <Button variant="secondary" disabled={!selected.length || resolve.isPending} onClick={() => resolve.mutate('link')}>确认是同一次观看</Button></>}
    </FieldGroup>}
    {resolve.error && <p className="notice error" role="alert">{resolve.error.message} 可刷新列表核对结果。</p>}
  </li>
}

export function EmbyEvidenceList({workId, visible = true}: {workId?: string; visible?: boolean}) {
  const [offset, setOffset] = useState(0)
  const query = useQuery({queryKey: ['emby-evidence', workId, offset], enabled: visible, queryFn: ({signal}) => api.getEvidence(workId, offset, signal), retry: false})
  return <div><div className="emby-actions"><p className="subtle">只有疑难记录需要核对；确认只保存本地历史，可在作品中补日期或撤销。</p><Button variant="link" onClick={() => {void query.refetch()}}>刷新待确认记录</Button></div>
    {query.isPending ? <p role="status">正在读取…</p> : query.error ? <p className="notice error" role="alert">{query.error.message}</p> : <>
      {!query.data?.total && <p className="muted">没有待确认的 Emby 记录。</p>}
      <ul className="emby-evidence-list">{query.data?.items.map(row => <EvidenceRow key={`${row.id}-${row.revision}`} row={row} visible={visible} />)}</ul>
      {query.data && query.data.total > 24 && <div className="emby-actions"><Button variant="link" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 24))}>上一页</Button><span>{offset + 1}–{Math.min(offset + 24, query.data.total)} / {query.data.total}</span><Button variant="link" disabled={offset + 24 >= query.data.total} onClick={() => setOffset(offset + 24)}>下一页</Button></div>}
    </>}
  </div>
}

export function EmbyWatchingSettings() {
  const cache = useQueryClient(), refresh = useRefresh()
  const status = useQuery({queryKey: ['emby-watching'], queryFn: ({signal}) => api.getEmbyWatching(signal), retry: false})
  const [expanded, setExpanded] = useState(false), [preview, setPreview] = useState<api.EmbyImport | null>(null), [key, setKey] = useState('')
  const update = useMutation({mutationFn: (patch: Parameters<typeof api.setEmbyWatching>[1]) => api.setEmbyWatching(status.data!, patch), retry: false,
    onSuccess: value => cache.setQueryData(['emby-watching'], value)})
  const load = useMutation({mutationFn: api.previewEmby, retry: false, onSuccess: value => {setPreview(value); setKey(crypto.randomUUID()); apply.reset()}})
  const more = useMutation({mutationFn: () => api.readEmbyPreview(preview!.preview_id, preview!.items.length), retry: false,
    onSuccess: value => setPreview(old => old ? {...value, items: [...old.items, ...value.items]} : value)})
  const apply = useMutation({mutationFn: () => api.applyEmbyPreview(preview!.preview_id, key), retry: false, onSuccess: refresh})
  return <section className="emby-watching-settings"><h2>Emby 观看辅助</h2>
    <p className="muted">从已确认对应的媒体补充观看记录。日常点集、补录和时间线可直接在作品中使用。</p>
    {status.isPending ? <p role="status">正在读取联动状态…</p> : status.error ? <p role="alert">{status.error.message}</p> : status.data && <>
      {!status.data.configured && <p className="subtle">尚未配置观看用户。连接 Emby 后，还需指定仅采集你自己的播放记录。</p>}
      <p className="subtle">已保存 {status.data.mapped_media} 个媒体对应。入库关联用于找媒体，章节对应用于识别看了哪集，两者分别确认。</p>
      <details className="emby-disclosure"><DisclosureSummary><Icon name="watching" /><span><strong>自动记录播放</strong><small>{status.data.enabled ? '已开启接收' : '可选 · 需要兼容的播放通知'}</small></span></DisclosureSummary><div className="emby-disclosure-body">
      <label className="preference-row"><span>接收我的播放记录</span><Switch aria-label="接收我的播放记录" checked={status.data.enabled} disabled={((!status.data.configured || !status.data.webhook_configured) && !status.data.enabled) || update.isPending} onCheckedChange={enabled => update.mutate({enabled})} /></label>
      <label className="preference-row"><span>可靠完成自动记入历史</span><Switch aria-label="可靠完成自动记入历史" checked={status.data.auto_record} disabled={!status.data.enabled || update.isPending} onCheckedChange={auto_record => update.mutate({auto_record})} /></label>
      <label className="preference-row"><span>自动同步新完成的 Bangumi 集状态</span><Switch aria-label="自动同步新完成的 Bangumi 集状态" checked={status.data.sync_episodes} disabled={!status.data.enabled || !status.data.auto_record || update.isPending} onCheckedChange={sync_episodes => update.mutate({sync_episodes})} /></label>
      <p className="subtle">{status.data.webhook_configured ? '通知接收已配置' : '通知接收尚未配置'}{status.data.last_received_at ? ` · 最近收到 ${new Date(status.data.last_received_at).toLocaleString()}` : ' · 尚未收到播放通知'}。旧记录导入和疑难确认不会自动写回。</p>
      {!status.data.webhook_configured && <p className="subtle">需要先核对 Emby 通知兼容性并配置独立来源认证。旧记录预览不需要开启自动记录。</p>}
      </div></details>
    </>}
    {update.error && <p className="notice error" role="alert">{update.error.message}</p>}
    <details className="emby-disclosure" onToggle={e => setExpanded(e.currentTarget.open)}><DisclosureSummary><Icon name="history" /><span><strong>旧记录与待确认播放</strong><small>先核对媒体／章节，再预览已看摘要</small></span></DisclosureSummary><div className="emby-disclosure-body">
      <p className="subtle">先在作品详情核对媒体与章节。旧已看标记先放入待确认列表，不按播放次数生成多次观看，也不把最后播放时间当完成日期。</p>
      {status.data?.mapped_media === 0 && <p className="notice">尚无媒体／章节对应，未读取 Emby 旧记录。先在作品中关联具体电影或季，再打开「Emby 章节对应」核对。</p>}
      <Button variant="secondary" disabled={!status.data?.configured || !status.data.mapped_media || load.isPending || apply.isPending} onClick={() => load.mutate()}>{load.isPending ? '正在核对…' : '预览 Emby 旧已看记录'}</Button>
      {preview && <div className="emby-import-preview"><p>已核对 {preview.checked_media} 个对应媒体。共 {preview.total} 个已看媒体 · 待核对完整观看</p>
        {preview.total === 0 && <p className="subtle">这些已对应媒体没有 Emby 已看标记；本次未扫描未对应的媒体，也未生成观看记录。</p>}
        <ul>{preview.items.map(item => <li key={item.item_id}>{item.name}{item.episode_ids.length > 1 ? ' · 合并集' : ''}</li>)}</ul>
        {preview.items.length < preview.total && <Button variant="link" disabled={more.isPending} onClick={() => more.mutate()}>查看更多（{preview.items.length}/{preview.total}）</Button>}
        <Button variant="secondary" disabled={apply.isPending || apply.isSuccess || !preview.total} onClick={() => apply.mutate()}>{apply.isPending ? '正在保存…' : '加入待确认列表'}</Button>
        {apply.isSuccess && <p role="status">已加入 {apply.data.created} 条，保留 {apply.data.kept} 条已有证据。</p>}
      </div>}
      {(load.error || more.error || apply.error) && <p className="notice error" role="alert">{(load.error ?? more.error ?? apply.error)?.message} 可用原预览再次核对保存结果。</p>}
      <EmbyEvidenceList visible={expanded} />
    </div></details>
  </section>
}

export function EmbyWatchMapping({workId}: {workId: string}) {
  const [open, setOpen] = useState(false), [itemId, setItemId] = useState(''), [chapters, setChapters] = useState<number[]>([]), [offset, setOffset] = useState(0)
  const refresh = useRefresh()
  const items = useQuery({queryKey: ['emby-watch-items', workId], enabled: open, queryFn: ({signal}) => api.getEmbyItems(workId, signal), retry: false})
  const mappings = useQuery({queryKey: ['emby-mappings', workId], enabled: open, queryFn: ({signal}) => api.getMappings(workId, signal), retry: false})
  const episodes = useQuery({queryKey: ['emby-map-episodes', workId, offset], enabled: open && items.data?.items.find(i => i.item_id === itemId)?.kind === 'episode', queryFn: ({signal}) => getEpisodes(workId, null, offset, signal), retry: false})
  const current = mappings.data?.find(i => i.item_id === itemId)
  const chosen = items.data?.items.find(i => i.item_id === itemId)
  const save = useMutation({mutationFn: () => api.saveMapping(workId, itemId, chosen?.kind === 'movie' ? [] : chapters, current?.revision ?? 0), retry: false, onSuccess: refresh})
  const disable = useMutation({mutationFn: (mapping: api.EmbyMapping) => api.saveMapping(workId, mapping.item_id, mapping.episode_ids, mapping.revision, false), retry: false, onSuccess: refresh})
  return <details className="emby-mapping emby-disclosure" onToggle={e => setOpen(e.currentTarget.open)}><DisclosureSummary><Icon name="link" /><span><strong>Emby 章节对应</strong><small>仅用于旧记录导入与自动播放记录</small></span></DisclosureSummary><div className="emby-disclosure-body">
    <p className="subtle">先关联电影或具体季，再明确选择对应章节。分季、特别篇和合并集按实际内容选择；改映射只影响之后的采集。</p>
    {items.data?.items.length === 0 && <p className="notice">没有可核对的媒体。请先通过「关联媒体」选择具体电影／季，再检查入库；不需要 Emby 时可直接使用页面记集和补录。</p>}
    {(items.error || mappings.error) && <p className="notice error" role="alert">{(items.error ?? mappings.error)?.message}</p>}
    <FieldGroup><Field><FieldLabel htmlFor={`emby-item-${workId}`}>Emby 媒体</FieldLabel><Select id={`emby-item-${workId}`} value={itemId} disabled={save.isPending} options={[{value: '', label: '选择已关联范围内的媒体'}, ...(items.data?.items ?? []).map(item => ({value: item.item_id, label: item.name}))]} onValueChange={id => {
      setItemId(id); setChapters(mappings.data?.find(m => m.item_id === id)?.episode_ids ?? []); setOffset(0); save.reset()
    }} /></Field>
      {chosen?.kind === 'movie' && <p className="subtle">电影对应整部作品，无需虚构章节。自动记录不会改变作品五态。</p>}
      {chosen?.kind === 'episode' && <Field><FieldLabel>对应 Bangumi 章节（合并文件可多选）</FieldLabel>
        {episodes.isPending ? <p role="status">正在读取章节…</p> : episodes.error ? <p role="alert">{episodes.error.message}</p> : <div className="emby-chapters">{episodes.data?.items.map(ep => <label key={ep.episode_id} className="emby-check"><Checkbox checked={chapters.includes(ep.episode_id)} disabled={save.isPending} onCheckedChange={checked => setChapters(checked ? [...chapters, ep.episode_id] : chapters.filter(id => id !== ep.episode_id))} /><span>{ep.episode_type === 0 ? '正篇' : '特别章节'} {ep.sort} · {ep.name_cn || ep.name}</span></label>)}</div>}
        {episodes.data && episodes.data.total > 100 && <div className="emby-actions"><Button variant="link" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 100))}>前 100 集</Button><Button variant="link" disabled={offset + 100 >= episodes.data.total} onClick={() => setOffset(offset + 100)}>后 100 集</Button></div>}
        <p className="subtle">已选 {chapters.length} 章，最多 100 章；不会按相同集号自动猜测。</p></Field>}
      <Button variant="secondary" disabled={!chosen || save.isPending || (chosen.kind === 'episode' && (!chapters.length || chapters.length > 100))} onClick={() => save.mutate()}>{save.isPending ? '正在保存…' : '确认对应关系'}</Button>
    </FieldGroup>
    {save.isSuccess && <p role="status">对应关系已保存，之后的播放按此采集。</p>}
    {(save.error || disable.error) && <p className="notice error" role="alert">{(save.error ?? disable.error)?.message}</p>}
    <ul className="emby-mapping-list">{mappings.data?.filter(m => m.active).map(mapping => <li key={mapping.id}><span>{mapping.item_name} · {mapping.episode_ids.length ? `${mapping.episode_ids.length} 个章节` : '整部电影'}</span><Button variant="link" disabled={disable.isPending} onClick={() => disable.mutate(mapping)}>解除对应</Button></li>)}</ul>
    <EmbyEvidenceList workId={workId} visible={open} />
  </div></details>
}
