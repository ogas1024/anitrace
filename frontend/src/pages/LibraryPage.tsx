import { Button } from '../components/ui/Button'
import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, Navigate, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { collectionSortOptions, getDemoCatalog, getDemoRecommendations } from '../api/demoLibrary'
import { getLibrary, searchWorks, getRecommendations } from '../api/collections'
import { isDemoMode } from '../api/mode'
import { integrationsQuery } from '../api/integrations'
import { preferencesQuery } from '../api/preferences'
import { requestJson } from '../api/client'
import type { Preferences } from '../api/preferences'
import type { MediaFilter } from '../api/demoLibrary'
import type { CollectionStatus } from '../api/types'
import { Select } from '../components/ui/Select'
import { collectionOptions } from '../components/ui/collectionOptions'
import { ToggleGroup, ToggleGroupItem } from '../components/ui/ToggleGroup'
import { Icon } from '../components/Icon'
import { PosterCard } from '../components/PosterCard'
import { collectionLabels, readScoresPreference, writeScoresPreference } from '../components/libraryPresentation'

function Recommendations({showScores}: {showScores: boolean}) {
  const query = useQuery({queryKey: [isDemoMode ? 'demo-recommendations' : 'recommendations'], queryFn: ({signal}) => isDemoMode ? getDemoRecommendations(signal) : getRecommendations(signal), retry: false, refetchOnWindowFocus: false, refetchOnReconnect: false})
  if (query.isPending) return <p role="status">正在从想看中挑选…</p>
  if (query.isError) return <p role="alert">暂时无法读取想看。<Button variant="link" className="text-button" onClick={() => void query.refetch()}>重试</Button></p>
  if (!query.data.items.length) return <Link className="button secondary" to="/search">搜索作品</Link>
  return <section className="recommendations"><div className="section-heading"><h2>接下来，看点什么</h2><Button variant="link" className="text-button" onClick={() => void query.refetch()}>换一批</Button></div>
    <div className="poster-grid">{query.data.items.map(work => <PosterCard key={work.id} work={work} showScores={showScores} />)}</div>
  </section>
}

export function LibraryPage({search = false}: {search?: boolean}) {
  const {status: routeStatus = 'watching'} = useParams()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const q = (params.get('q') ?? '').slice(0, 200).trim()
  const rawMedia = params.get('media')
  const media: MediaFilter = rawMedia === 'present' || rawMedia === 'absent' ? rawMedia : 'all'
  const rawOffset = Number(params.get('offset') ?? 0)
  const offset = Number.isSafeInteger(rawOffset) && rawOffset >= 0 ? rawOffset : 0
  const validStatus = Object.hasOwn(collectionLabels, routeStatus)
  const status = routeStatus as CollectionStatus
  const [demoScores, setShowScores] = useState(readScoresPreference)
  const cache = useQueryClient()
  const preferences = useQuery({...preferencesQuery, enabled: !isDemoMode})
  const connections = useQuery({...integrationsQuery, enabled: !isDemoMode})
  const bangumi = connections.data?.find(item => item.provider === 'bangumi')
  const initialized = isDemoMode || Boolean(bangumi?.last_success_at || bangumi?.has_collection_snapshot)
  const showScores = isDemoMode ? demoScores : preferences.data?.show_ratings ?? false
  const saveScores = useMutation({mutationFn: (show_ratings: boolean) => requestJson<Preferences>('/preferences', {method: 'PATCH', body: JSON.stringify({show_ratings})}), onSuccess: value => cache.setQueryData(['preferences'], value), retry: false})
  const sort = collectionSortOptions.find(option => option.value === params.get('sort'))?.value ?? 'default'
  const filters = {sort: search ? undefined : sort, status: search ? undefined : status, q, media, offset}
  const catalog = isDemoMode ? 'demo-catalog' : 'catalog'
  const query = useQuery({queryKey: [catalog, search ? 'search' : 'library', filters], queryFn: ({signal}) => isDemoMode ? getDemoCatalog(filters, signal) : search ? searchWorks(q, offset, signal) : getLibrary(filters, signal),
    enabled: search ? Boolean(q) : validStatus && initialized, retry: false, refetchOnWindowFocus: false})
  const title = search ? '搜索' : collectionLabels[status]
  useEffect(() => { document.title = `${title ?? '收藏'} · AniTrace` }, [title])

  function updateParams(values: Record<string, string>) {
    const next = new URLSearchParams(params)
    next.delete('offset')
    for (const [key, value] of Object.entries(values)) value ? next.set(key, value) : next.delete(key)
    setParams(next)
  }
  function changeCategory(value: string) {
    const next = new URLSearchParams(params)
    next.delete('offset')
    navigate({pathname: `/library/${value}`, search: next.toString()})
  }
  function toggleScores() {
    if (!isDemoMode) { saveScores.mutate(!showScores); return }
    setShowScores(!showScores)
    writeScoresPreference(!showScores)
  }
  if (!search && !validStatus) return <Navigate to="/library/watching" replace />
  const isSearchStart = search && !q
  return <div className="library-page content-width">
    <div className="library-heading">
      <div><p className="library-eyebrow">{search ? '发现下一部喜欢的作品' : '我的动画收藏'}</p><h1 tabIndex={-1}>{title}<span className="library-count">{query.data && !isSearchStart ? query.data.total : ''}</span></h1></div>
    </div>
    <div className="library-toolbar">
      {(!search || isDemoMode) && <ToggleGroup className="media-filters" aria-label="入库筛选" spacing={1} value={[media]} onValueChange={values => {if (values[0]) updateParams({media: values[0] === 'all' ? '' : values[0]})}}>
        {([['all', '全部'], ['present', '已入库'], ['absent', '未入库']] as const).map(([value, label]) => <ToggleGroupItem key={value} value={value}>{label}</ToggleGroupItem>)}
      </ToggleGroup>}
      <div className="library-tools">
        {!search && <Select aria-label="收藏排序" className="ui-select-quiet" value={sort} options={collectionSortOptions}
          onValueChange={value => updateParams({sort: value === 'default' ? '' : value})} />}
        <button className={`score-toggle ${showScores ? 'is-active' : ''}`} aria-label="显示评分与排名" aria-pressed={showScores} disabled={saveScores.isPending || (!isDemoMode && !preferences.data)} onClick={toggleScores}><Icon name="star" size={15} /><span>评分</span></button>
        {!search && <><label className="sr-only" htmlFor="collection-category">收藏分类</label><Select id="collection-category" className="ui-select-quiet" value={status} options={collectionOptions} onValueChange={changeCategory} /></>}
      </div>
    </div>
    {isDemoMode && <p className="library-demo-note">本地示范 · 公开条目与海报，收藏和入库状态为演示数据{search ? '；仅搜索这 21 条示范作品。' : '。'}</p>}
    {!isDemoMode && <p className="library-demo-note">{bangumi?.last_success_at ? `最近同步 ${new Date(bangumi.last_success_at).toLocaleString()}` : bangumi?.has_collection_snapshot ? '正在显示本地快照，待同步确认' : '收藏尚未同步'} · <Link to="/settings">连接与刷新</Link>{bangumi?.state === 'error' && (bangumi.error_code === 'NOT_CONNECTED' ? ' · 尚未连接' : initialized ? ' · 连接异常，保留上次收藏' : ' · 连接异常，请检查设置')}</p>}
    {saveScores.error && <p className="notice error" role="alert">{saveScores.error.message}</p>}
    {!search && !isDemoMode && connections.isPending ? <p role="status">正在读取连接状态…</p> : !search && !initialized ? <div className="library-empty"><h2>连接你的 Bangumi 收藏</h2><p>完成首次同步后，你的作品会出现在这里。</p><Link className="button secondary" to="/settings">前往设置</Link></div> : isSearchStart ? <div className="library-empty search-start"><Icon name="search" size={34} /><h2>从一个名字开始</h2><p>{isDemoMode ? '这里暂未连接你的 Bangumi 账户。' : '搜索 Bangumi 动画条目，选择状态后加入收藏。'}</p>
      <div className="search-examples">{['葬送的芙莉莲', '孤独摇滚！', '夏目友人帐'].map(term => <button key={term} onClick={() => updateParams({q: term})}>{term}<Icon name="arrow" size={14} /></button>)}</div>
    </div> : query.isPending ? <><p className="sr-only" role="status">正在读取作品…</p><div className="poster-grid skeleton-grid" aria-hidden="true">{Array.from({length: 12}, (_, index) => <div key={index}><div className="poster-frame" /><div className="skeleton-line" /></div>)}</div></>
      : !query.data ? <div className="library-empty" role="alert"><h2>暂时无法读取作品</h2><p>{query.error?.message}</p><Button variant="secondary" className="button secondary" onClick={() => void query.refetch()}>重新读取</Button></div>
      : <>
        {query.isRefetchError && <p className="notice error" role="alert">刷新失败，正在显示上次读取的内容。<Button variant="link" className="text-button" onClick={() => void query.refetch()}>重试</Button></p>}
        {query.data.items.length ? <div className="poster-grid">{query.data.items.map(work => <PosterCard key={work.id} work={work} showScores={showScores} showStatus={search} />)}</div>
          : <div className="library-empty"><Icon name="library" size={34} /><h2>{offset ? '这一页没有作品' : search ? '没有找到这部作品' : media !== 'all' ? '没有符合筛选的作品' : '这里暂时没有作品'}</h2>
            <p>{search ? (isDemoMode ? '可以换个名字试试，当前只搜索公开示范条目。' : '可以换个名字试试。') : media !== 'all' ? '未关联和状态未知的作品不计入“未入库”。' : '可以先去想看里挑一部喜欢的作品。'}</p>
            {(media !== 'all' || offset > 0) && <Button variant="secondary" className="button secondary" onClick={() => updateParams({media: '', offset: ''})}>查看全部</Button>}
          </div>}
        {!search && status === 'watching' && !q && media === 'all' && query.data.total === 0 && <Recommendations showScores={showScores} />}
        {(query.data.total > query.data.limit || offset > 0) && <nav className="pagination" aria-label="翻页"><Button variant="secondary" className="button secondary" disabled={offset === 0} onClick={() => updateParams({offset: String(Math.max(0, offset - query.data!.limit))})}>上一页</Button><span>{Math.floor(offset / query.data.limit) + 1} / {Math.max(1, Math.ceil(query.data.total / query.data.limit))}</span><Button variant="secondary" className="button secondary" disabled={offset + query.data.limit >= query.data.total} onClick={() => updateParams({offset: String(offset + query.data!.limit)})}>下一页</Button></nav>}
      </>}
  </div>
}
