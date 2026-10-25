import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, Navigate, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { getDemoCatalog, getDemoRecommendations } from '../api/demoLibrary'
import type { MediaFilter } from '../api/demoLibrary'
import type { CollectionStatus } from '../api/types'
import { Icon } from '../components/Icon'
import { PosterCard } from '../components/PosterCard'
import { collectionLabels, readScoresPreference } from '../components/libraryPresentation'

function Recommendations({showScores}: {showScores: boolean}) {
  const query = useQuery({queryKey: ['demo-recommendations'], queryFn: ({signal}) => getDemoRecommendations(signal), retry: false, refetchOnWindowFocus: false, refetchOnReconnect: false})
  if (query.isPending) return <p role="status">正在从想看中挑选…</p>
  if (query.isError) return <p role="alert">暂时无法读取想看。<button className="text-button" onClick={() => void query.refetch()}>重试</button></p>
  if (!query.data.items.length) return <Link className="button secondary" to="/search">搜索作品</Link>
  return <section className="recommendations"><div className="section-heading"><h2>接下来，看点什么</h2><button className="text-button" onClick={() => void query.refetch()}>换一批</button></div>
    <div className="poster-grid">{query.data.items.map(work => <PosterCard key={work.id} work={work} showScores={showScores} />)}</div>
  </section>
}

export function LibraryPage({search = false}: {search?: boolean}) {
  const {status: routeStatus = 'watching'} = useParams()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const q = search ? (params.get('q') ?? '').slice(0, 200).trim() : ''
  const rawMedia = params.get('media')
  const media: MediaFilter = rawMedia === 'present' || rawMedia === 'absent' ? rawMedia : 'all'
  const rawOffset = Number(params.get('offset') ?? 0)
  const offset = Number.isSafeInteger(rawOffset) && rawOffset >= 0 ? rawOffset : 0
  const validStatus = Object.hasOwn(collectionLabels, routeStatus)
  const status = routeStatus as CollectionStatus
  const [draft, setDraft] = useState(q)
  const [showScores, setShowScores] = useState(readScoresPreference)
  useEffect(() => { setDraft(q) }, [q])
  const filters = {status: search ? undefined : status, q, media, offset}
  const query = useQuery({queryKey: ['demo-catalog', filters], queryFn: ({signal}) => getDemoCatalog(filters, signal),
    enabled: search ? Boolean(q) : validStatus, retry: false, refetchOnWindowFocus: false})
  const title = search ? '搜索' : collectionLabels[status]
  useEffect(() => { document.title = `${title ?? '收藏'} · AniTrace` }, [title])

  function updateParams(values: Record<string, string>) {
    const next = new URLSearchParams(params)
    next.delete('offset')
    for (const [key, value] of Object.entries(values)) value ? next.set(key, value) : next.delete(key)
    setParams(next)
  }
  function toggleScores() {
    setShowScores(!showScores)
    try { localStorage.setItem('anitrace-show-scores', String(!showScores)) } catch { /* Optional. */ }
  }
  if (!search && !validStatus) return <Navigate to="/library/watching" replace />
  const isSearchStart = search && !q
  return <div className="library-page content-width">
    <div className="library-heading">
      <div><p className="library-eyebrow">{search ? '发现下一部喜欢的作品' : '我的动画收藏'}</p><h1>{title}<span className="library-count">{query.data && !isSearchStart ? query.data.total : ''}</span></h1></div>
      {!search && <Link className="library-search-shortcut" to="/search"><Icon name="search" size={18} /><span>搜索作品</span></Link>}
    </div>
    {search && <form className="library-search" role="search" onSubmit={event => { event.preventDefault(); updateParams({q: draft.trim()}) }}>
      <Icon name="search" size={22} /><label className="sr-only" htmlFor="library-query">作品名称</label>
      <input id="library-query" type="search" value={draft} maxLength={200} placeholder="输入作品名称…" autoComplete="off" onChange={event => setDraft(event.target.value)} />
      <button className="button primary" type="submit">搜索</button>
    </form>}
    <div className="library-toolbar">
      <div className="media-filters" role="group" aria-label="入库筛选">
        {([['all', '全部'], ['present', '已入库'], ['absent', '未入库']] as const).map(([value, label]) => <button key={value} aria-pressed={media === value} onClick={() => updateParams({media: value === 'all' ? '' : value})}>{label}</button>)}
      </div>
      <div className="library-tools">
        <button className={`score-toggle ${showScores ? 'is-active' : ''}`} aria-pressed={showScores} onClick={toggleScores}>★ <span>评分</span></button>
        {!search && <><label className="sr-only" htmlFor="collection-category">收藏分类</label><select id="collection-category" value={status} onChange={event => navigate(`/library/${event.target.value}`)}>
          {Object.entries(collectionLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select></>}
      </div>
    </div>
    <p className="library-demo-note">本地示范 · 公开条目与海报，收藏和入库状态为演示数据{search ? '；仅搜索这 21 条示范作品。' : '。'}</p>
    {isSearchStart ? <div className="library-empty search-start"><Icon name="search" size={34} /><h2>从一个名字开始</h2><p>这里暂未连接你的 Bangumi 账户。</p>
      <div className="search-examples">{['葬送的芙莉莲', '孤独摇滚！', '夏目友人帐'].map(term => <button key={term} onClick={() => updateParams({q: term})}>{term}<Icon name="arrow" size={14} /></button>)}</div>
    </div> : query.isPending ? <><p className="sr-only" role="status">正在读取作品…</p><div className="poster-grid skeleton-grid" aria-hidden="true">{Array.from({length: 12}, (_, index) => <div key={index}><div className="poster-frame" /><div className="skeleton-line" /></div>)}</div></>
      : !query.data ? <div className="library-empty" role="alert"><h2>暂时无法读取作品</h2><p>{query.error?.message}</p><button className="button secondary" onClick={() => void query.refetch()}>重新读取</button></div>
      : <>
        {query.isRefetchError && <p className="notice error" role="alert">刷新失败，正在显示上次读取的内容。<button className="text-button" onClick={() => void query.refetch()}>重试</button></p>}
        {query.data.items.length ? <div className="poster-grid">{query.data.items.map(work => <PosterCard key={work.id} work={work} showScores={showScores} showStatus={search} />)}</div>
          : <div className="library-empty"><Icon name="library" size={34} /><h2>{offset ? '这一页没有作品' : search ? '没有找到这部作品' : media !== 'all' ? '没有符合筛选的作品' : '这里暂时没有作品'}</h2>
            <p>{search ? '可以换个名字试试，当前只搜索公开示范条目。' : media !== 'all' ? '未关联和状态未知的作品不计入“未入库”。' : '可以先去想看里挑一部喜欢的作品。'}</p>
            {(media !== 'all' || offset > 0) && <button className="button secondary" onClick={() => updateParams({media: '', offset: ''})}>查看全部</button>}
          </div>}
        {!search && status === 'watching' && media === 'all' && query.data.total === 0 && <Recommendations showScores={showScores} />}
        {(query.data.total > query.data.limit || offset > 0) && <nav className="pagination" aria-label="翻页"><button className="button secondary" disabled={offset === 0} onClick={() => updateParams({offset: String(Math.max(0, offset - query.data!.limit))})}>上一页</button><span>{Math.floor(offset / query.data.limit) + 1} / {Math.max(1, Math.ceil(query.data.total / query.data.limit))}</span><button className="button secondary" disabled={offset + query.data.limit >= query.data.total} onClick={() => updateParams({offset: String(offset + query.data!.limit)})}>下一页</button></nav>}
      </>}
  </div>
}
