import { Button } from '../components/ui/Button'
import { useEffect, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useLocation, useParams } from 'react-router-dom'

import { getWork, workKey } from '../api/works'
import { WatchingPanel } from '../components/WatchingPanel'
import { Icon } from '../components/Icon'
import { MediaEditor } from '../components/MediaEditor'
import { EmbyWatchMapping } from '../components/EmbyWatching'
import { ResourceEditor } from '../components/ResourceEditor'
import { TmdbLinkEditor } from '../components/TmdbLinkEditor'
import { WorkSummary } from '../components/WorkSummary'
import { CollectionControl } from '../components/CollectionControl'
import { useScores } from '../api/preferences'
import { returnLabel, safeReturnPath } from '../components/libraryPresentation'
import { isDemoMode } from '../api/mode'

const DEMO_WORK_ID = '11111111-1111-4111-8111-111111111111'

export function WorkPage() {
  const { workId = '' } = useParams()
  const location = useLocation()
  const showScores = useScores()
  const editor = useRef<HTMLDialogElement>(null)
  const [failedArtwork, setFailedArtwork] = useState<string | null>(null)
  const query = useQuery({
    queryKey: workKey(workId),
    queryFn: ({ signal }) => getWork(workId, signal),
    retry: false,
    refetchOnWindowFocus: false,
  })
  useEffect(() => { document.title = `${query.data?.title ?? '作品详情'} · AniTrace` }, [query.data?.title])
  useEffect(() => {
    if (query.data && location.hash === '#watching') document.getElementById('watching')?.scrollIntoView({block: 'start'})
  }, [query.data?.id, location.hash])
  if (query.isPending) return <div className="page-message" role="status"><span className="loading-orbit" />正在读取作品…</div>
  if (!query.data) return <div className="page-message" role="alert">
    <Icon name="library" size={32} /><h1>暂时无法读取条目</h1>
    <p>{query.error?.message ?? '条目数据暂不可用。'}</p>
    <Button variant="secondary" className="button secondary" onClick={() => { void query.refetch() }}>重新读取</Button>
  </div>

  const work = query.data
  const isDemo = isDemoMode && work.id === DEMO_WORK_ID
  const title = work.title
  const originalTitle = work.original_title
  const artwork = work.image_url ?? (isDemo ? '/artwork/summer-window.png' : null)
  const visibleArtwork = artwork === failedArtwork ? null : artwork
  const collectionLabels = { wish: '想看', watching: '在看', completed: '看过', on_hold: '搁置', dropped: '抛弃' }
  const mediaLabels = { unlinked: '待关联', present: '已入库', absent: '未入库', unknown: '状态未知' }
  const returnPath = safeReturnPath(location.state?.from)

  return <>
    <section id="overview" className={`work-hero ${!isDemo ? 'poster-hero' : ''} ${visibleArtwork ? '' : 'without-artwork'}`} aria-labelledby="work-title">
      {visibleArtwork && <img className="hero-art" referrerPolicy="no-referrer" src={visibleArtwork} alt="" fetchPriority="high" onError={() => setFailedArtwork(visibleArtwork)} />}
      <div className="hero-shade" />
      <div className="hero-content content-width">
        <Link className="back-link" to={returnPath}><Icon name="back" size={16} />返回{returnLabel(returnPath)}</Link>
        {!isDemo && (visibleArtwork
          ? <img className="detail-poster" referrerPolicy="no-referrer" src={visibleArtwork} alt={`${title}海报`} onError={() => setFailedArtwork(visibleArtwork)} />
          : <div className="detail-poster poster-placeholder" role="img" aria-label={`${title}暂无海报`}><Icon name="library" size={40} /><span>暂无海报</span></div>)}
        <p className="hero-category">我的动画记录 <span />作品详情</p>
        <h1 id="work-title">{title}</h1>
        <p className="original-title">{originalTitle}</p>
        <div className="hero-meta">
          <span>{work.collection.status ? collectionLabels[work.collection.status] : '未加入收藏'}</span>
          {work.air_date && <span>{work.air_date}</span>}
          {isDemo && <span>原创示范作品</span>}
          {isDemoMode && !isDemo && <span>演示收藏状态</span>}
          {showScores && work.score !== null && <span>★ {work.score.toFixed(1)}</span>}
          {showScores && work.rank !== null && <span>#{work.rank}</span>}
        </div>
        <nav className="work-links" aria-label="作品相关链接">
          {work.links.bangumi && <a href={work.links.bangumi} target="_blank" rel="noopener noreferrer">Bangumi<Icon name="external" size={13} /></a>}
          {work.links.tmdb.map(link => <a key={link.url} href={link.url} target="_blank" rel="noopener noreferrer">{link.label}<Icon name="external" size={13} /></a>)}
          {work.resource.source_url && <a href={work.resource.source_url} target="_blank" rel="noopener noreferrer">资源来源<Icon name="external" size={13} /></a>}
          {work.media.state === 'present' && !work.media.stale && work.links.emby.map(link => <a key={link.url} href={link.url} target="_blank" rel="noopener noreferrer">{link.label}<Icon name="external" size={13} /></a>)}
        </nav>
        <WorkSummary key={work.id} summary={work.summary} />
        <CollectionControl work={work} hideQuick={!isDemoMode} />
        <div className="hero-actions">
          <Button variant="ghost" className="button secondary" onClick={() => editor.current?.showModal()}>
            <Icon data-icon="inline-start" name="edit" size={18} />编辑资源
          </Button>
          <a className="button quiet" href="#resource">查看当前资源<Icon name="down" size={17} /></a>
        </div>
      </div>
    </section>

    <div className="content-width detail-content">
      {query.isRefetchError && <p className="notice error" role="alert">刷新未完成，正在显示上次读取的内容；未保存的修改仍保留。</p>}
      {!isDemoMode && <WatchingPanel key={work.id} work={work} />}
      <div className="detail-grid">
        <ResourceEditor key={work.id} work={work} dialogRef={editor} />
        <section className="media-section" aria-labelledby="media-heading">
          <div className="section-heading"><h2 id="media-heading">媒体库</h2><Icon name="box" size={19} /></div>
          <div className="media-state"><span className={`state-dot ${work.media.state === 'present' && !work.media.stale ? 'present' : ''}`} />
            {work.media.stale ? '等待刷新' : mediaLabels[work.media.state]}
          </div>
          <p className="muted">{work.media.state === 'unlinked'
            ? '尚未关联 Emby 中的资源。'
            : isDemoMode ? '此处为演示入库状态。' : work.media.state === 'unknown' ? '暂时无法确认，刷新检查后再查看。' : work.media.state === 'present' ? '关联范围内至少有一项媒体，不代表整季齐全。' : '完整检查后，关联范围内未发现实际媒体。'}</p>
          {work.media.checked_at && <p className="subtle">上次确认 {new Date(work.media.checked_at).toLocaleString()}{work.media.state === 'unknown' && work.media.last_known_state ? ` · 当时${work.media.last_known_state === 'present' ? '已入库' : '未入库'}` : ''}</p>}
          {isDemoMode ? <p className="subtle">本地示范尚未连接你的 Emby。</p> : <><MediaEditor key={work.id} work={work} /><EmbyWatchMapping key={`watch-${work.id}`} workId={work.id} /></>}
        </section>
        <section aria-labelledby="tmdb-section-heading">
          <div className="section-heading">
            <h2 id="tmdb-section-heading">TMDB</h2>
            {!isDemoMode && <TmdbLinkEditor key={work.id} work={work} />}
          </div>
          {work.links.tmdb.length ? <ul className="tmdb-entries">
            {work.links.tmdb.map(link => <li key={link.url}>
              <a className="source-link" href={link.url} target="_blank" rel="noopener noreferrer">
                {link.label}<Icon name="external" size={14} />
              </a>
            </li>)}
          </ul> : <p className="muted">暂无对应的 TMDB 条目。</p>}
        </section>
      </div>
    </div>
  </>
}
