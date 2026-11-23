import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { applyImport, importPage, pendingImport, previewImport, recoverImport } from '../api/historyImports'
import type { ImportPreview, ImportResult } from '../api/historyImports'
import { Button } from './ui/Button'

const actionLabel = {create_baseline: '记为过去看过', keep_existing: '保留已有资料', covered_by_history: '已有观看记录'}

export function HistoryImport() {
  const client = useQueryClient()
  const [preview, setPreview] = useState<ImportPreview | null>(null)
  const [pending, setPending] = useState(pendingImport)
  const [result, setResult] = useState<ImportResult | null>(null)
  const [error, setError] = useState('')
  const [invalid, setInvalid] = useState(false)
  const load = useMutation({mutationFn: previewImport, retry: false, onMutate: () => {setError(''); setResult(null)},
    onSuccess: value => {setPreview(value); setInvalid(false)}, onError: reason => setError(reason.message)})
  const more = useMutation({mutationFn: () => importPage(preview!.preview_id, preview!.items.length), retry: false,
    onMutate: () => setError(''), onSuccess: value => setPreview(previous => previous?.preview_id === value.preview_id ? {...value, items: [...previous.items, ...value.items]} : previous),
    onError: reason => {setError(reason.message); if ('code' in reason && ['PREVIEW_STALE', 'PREVIEW_EXPIRED', 'SYNC_REQUIRED', 'NOT_FOUND'].includes(String(reason.code))) setInvalid(true)}})
  const apply = useMutation({mutationFn: (recover: boolean) => recover ? recoverImport() : applyImport(preview!.preview_id), retry: false,
    onMutate: () => setError(''), onSuccess: value => {
      setResult(value); setPreview(null)
      for (const key of ['timeline', 'watching', 'viewings']) void client.invalidateQueries({queryKey: [key]})
    }, onError: reason => {setError(reason.message); if (!pendingImport()) setInvalid(true)},
    onSettled: () => setPending(pendingImport())})
  const busy = load.isPending || more.isPending || apply.isPending
  return <section className="history-import" aria-labelledby="history-import-title">
    <h3 id="history-import-title">过去看过</h3>
    <p className="subtle">将 Bangumi 收藏中的「看过」记到这里。日期先留空，之后可以在作品中补充；已有资料会保留，不推算观看次数。</p>
    {!pending && <Button variant="secondary" disabled={busy} onClick={() => load.mutate()}>{load.isPending ? '正在预览…' : preview ? '重新预览' : '预览 Bangumi 看过的作品'}</Button>}
    {pending && <div role="status"><p>上次导入结果尚待确认，请先取回结果。</p><Button variant="secondary" disabled={busy} onClick={() => apply.mutate(true)}>{apply.isPending ? '正在确认…' : '确认上次导入结果'}</Button></div>}
    {error && <p className="notice error" role="alert">{error}</p>}
    {preview && <div className="history-import-preview" aria-busy={busy}>
      <p role="status">共 {preview.total} 部 · 新增 {preview.counts.create_baseline} 部 · 保留 {preview.counts.keep_existing} 部 · 已有观看记录 {preview.counts.covered_by_history} 部</p>
      {preview.total === 0 ? <p className="muted">这份收藏中还没有标为看过的作品。</p> : <ul className="history-import-list">{preview.items.map(item => <li key={item.work.id}>
        <Link to={`/subjects/${item.work.id}`}>{item.work.name_cn || item.work.name}</Link><span className="muted">{actionLabel[item.action]}</span>
      </li>)}</ul>}
      {preview.items.length < preview.total && <Button variant="link" disabled={busy || invalid || Boolean(pending)} onClick={() => more.mutate()}>{more.isPending ? '正在读取…' : `查看更多（${preview.items.length}/${preview.total}）`}</Button>}
      <p className="subtle">仅记录「曾经看过」，不会修改 Bangumi。预览保留 15 分钟，确认时会核对最新资料。</p>
      <Button disabled={busy || invalid || Boolean(pending) || preview.total === 0} onClick={() => apply.mutate(false)}>{apply.isPending ? '正在保存…' : preview.counts.create_baseline ? `确认记下 ${preview.counts.create_baseline} 部` : '确认保留已有资料'}</Button>
    </div>}
    {result && <p role="status">已确认：新增 {result.created} 部，保留 {result.kept} 部，已有观看记录 {result.covered} 部。可到 <Link to="/history?time=unknown">观看记录</Link> 查看，也可进入作品补日期。</p>}
  </section>
}
