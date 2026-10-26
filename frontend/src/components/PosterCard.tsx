import { Link, useLocation } from 'react-router-dom'
import type { WorkCard } from '../api/types'
import { Icon } from './Icon'
import { collectionLabels, mediaLabel } from './libraryPresentation'
import { CollectionControl } from './CollectionControl'

export function PosterCard({work, showScores = false, showStatus = false}: {work: WorkCard; showScores?: boolean; showStatus?: boolean}) {
  const location = useLocation()
  const present = work.media.state === 'present' && !work.media.stale
  return <article className="poster-card">
    <Link to={`/subjects/${work.id}`} state={{from: location.pathname + location.search}} aria-label={`查看《${work.title}》`}>
      <div className="poster-frame">
        <span className="poster-fallback" aria-hidden="true"><Icon name="library" size={32} /></span>
        {work.image_url && <img key={work.image_url} referrerPolicy="no-referrer" src={work.image_url} alt="" loading="lazy" decoding="async" onError={event => { event.currentTarget.style.visibility = 'hidden' }} />}
        <span className={`poster-availability ${present ? 'is-present' : ''}`}><Icon name={present ? 'check' : 'box'} size={12} />{mediaLabel(work.media)}</span>
        {showScores && work.score !== null && <span className="poster-score" aria-label={`Bangumi 评分 ${work.score}`}>★ {work.score.toFixed(1)}</span>}
      </div>
      <h2 title={work.title}>{work.title}</h2>
      <p className={`poster-caption ${showStatus && showScores ? 'expanded' : ''}`}><span>{work.air_date?.slice(0, 4) ?? '年份未知'}</span>
        {showStatus && <span>{work.collection.status ? collectionLabels[work.collection.status] : '未收藏'}</span>}
        {showScores && work.rank !== null && <span aria-label={`Bangumi 排名 ${work.rank}`}>#{work.rank}</span>}
      </p>
    </Link>
    <CollectionControl work={work} compact />
  </article>
}
