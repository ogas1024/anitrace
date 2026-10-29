import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { applyLinks, previewLinks, type LinkPreview } from '../api/media'
import { Button } from './ui/Button'
import { Select } from './ui/Select'
import { Icon } from './Icon'

const errors: Record<string, string> = {
  RANGE_CONFLICT: '与其它作品的关联范围重叠，需要人工核对',
  BUDGET_EXCEEDED: '本批查询已达上限', TOO_MANY_CANDIDATES: '候选过多，需要缩小搜索范围',
  BUSY: '正在同步，请稍后重试', NOT_CONFIGURED: '尚未配置用于核对的服务连接',
}

export function MediaLinker({configured}: {configured: boolean}) {
  const cache = useQueryClient()
  const [open, setOpen] = useState(false)
  const [preview, setPreview] = useState<LinkPreview | null>(null)
  const [choices, setChoices] = useState<Record<string, string>>({})
  const load = useMutation({mutationFn: previewLinks, retry: false, onSuccess: value => {
    setPreview(value); setChoices({}); save.reset()
    for (const key of ['work', 'catalog', 'recommendations', 'emby-watch-items', 'integrations']) void cache.invalidateQueries({queryKey: [key]})
  }})
  const save = useMutation({mutationFn: () => applyLinks(preview!.preview_id,
    Object.entries(choices).filter(([, id]) => id).map(([work_id, item_id]) => ({work_id, item_id}))),
    retry: false, onSuccess: () => {
      for (const key of ['work', 'catalog', 'recommendations', 'emby-watch-items', 'integrations']) void cache.invalidateQueries({queryKey: [key]})
    }})
  const count = Object.values(choices).filter(Boolean).length
  const busy = load.isPending || save.isPending
  return <details className="emby-disclosure media-linker" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary><Icon name="link" /><span><strong>自动关联媒体</strong><small>匹配未关联收藏，明确的直接关联，歧义再确认</small></span><Icon name="down" /></summary>
    {open && <div className="emby-disclosure-body">
      <p className="subtle">每批最多 12 部。名称和完整逐集放送日期唯一对应时，直接保存具体季／集范围；电影核对类型与上映日期。缺少信息或有歧义时留给你选择，已有关系保持不变。</p>
      <div className="emby-actions"><Button variant="secondary" disabled={!configured || busy} onClick={() => load.mutate(null)}>{load.isPending ? '正在匹配并关联…' : '自动关联未关联收藏'}</Button>
        {preview?.next_after && <Button variant="link" disabled={busy || (!save.isSuccess && count > 0)} onClick={() => load.mutate(preview.next_after)}>下一批（剩余 {preview.remaining} 部）</Button>}</div>
      {!configured && <p className="subtle">先配置 Emby 连接，再查找媒体。</p>}
      {load.error && <p className="notice error" role="alert">{load.error.message} 当前选择已保留。</p>}
      {preview && <>
        <p role="status">本批检查 {preview.items.length} 部，自动关联 {preview.linked} 部，待处理 {preview.items.length - preview.linked - (save.isSuccess ? save.data.linked : 0)} 部。关联后可刷新入库状态；不会自动导入观看历史。</p>
        {!preview.items.length && <p role="status">本批没有待关联的收藏，可从头重新检查。</p>}
        <ul className="media-link-suggestions">{preview.items.map(row => <li key={row.work_id}>
          <div className="media-link-heading"><Link to={`/subjects/${row.work_id}`}>{row.title}</Link><small className="subtle">{row.air_date ?? '放送日期未知'}</small></div>
          {row.linked ? <p className="media-link-confirmed"><Icon name="check" />已自动关联：{row.linked_label}</p>
            : row.error_code ? <p className="notice error" role="alert">{errors[row.error_code] ?? '读取未完成'}，仍未关联；可重试或进入作品手动搜索。</p>
            : !row.candidates.length ? <p className="subtle">未找到名称一致的候选，仍未关联；可进入作品改名搜索。这不代表未入库。</p>
            : <><Select aria-label={`为《${row.title}》选择媒体`} value={choices[row.work_id] ?? ''} disabled={busy || save.isSuccess}
              options={[{value: '', label: `暂不关联 · ${row.candidates.length} 个候选`}, ...row.candidates.map(c => ({value: c.item_id,
                label: `${c.name} · ${c.kind === 'movie' ? '电影' : `第 ${c.season_number} 季`}${c.year ? ` · ${c.year}` : ''}${c.tmdb_id ? ` · TMDB ${c.tmdb_id}` : ''}`}))]}
              onValueChange={id => {setChoices(old => ({...old, [row.work_id]: id})); save.reset()}} />
              <small className="subtle">核对年份与分部范围。需要拆季／限定集数时，进入作品关联。</small></>}
        </li>)}</ul>
        {preview.items.some(row => !row.linked && row.candidates.length) && <Button variant="secondary" disabled={!count || busy || save.isSuccess} onClick={() => save.mutate()}>{save.isPending ? '正在核对并保存…' : `保存所选 ${count} 部关联`}</Button>}
      </>}
      {save.error && <p className="notice error" role="alert">{save.error.message} 选择已保留；可用相同选择重试核对，或重新查找。</p>}
      {save.isSuccess && <p role="status">已保存 {save.data.linked} 部关联。点击「刷新 Emby 入库状态」检查媒体是否存在；旧观看记录仍需核对章节。</p>}
    </div>}
  </details>
}
