"""Public artwork with invented collection/media states, only for explicit local demo."""
import json
import random
from functools import lru_cache
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from sqlalchemy import select, update
from sqlalchemy.dialects.sqlite import insert
from pydantic import BaseModel, ConfigDict, Field
from typing import Annotated, Literal

from app.api.dependencies import get_session
from app.api.errors import ApiError, ErrorResponse
from app.api.schemas import CollectionSort, CollectionStatus, ExternalLink, Media, WorkCard, WorkDetail, WorkPageResult
from app.auth.dependencies import require_auth
from app.db.models import CollectionSnapshot, Work
from app.providers.demo import DEMO_WORK_ID
from app.services.bangumi import collection_order
from app.services.resources import get_work, utc_now

PRIORITY = [400602, 328609, 27364, 259, 9717, 10440, 115908, 110467, 317613, 253, 265, 1428]


@lru_cache
def catalog() -> list[dict]:
    rows = json.loads(Path(__file__).with_name('demo_catalog.json').read_text())
    return sorted(rows, key=lambda row: PRIORITY.index(row['subject_id']) if row['subject_id'] in PRIORITY else len(PRIORITY))


def work_id(subject_id: int) -> str:
    return str(uuid5(NAMESPACE_URL, f"anitrace:demo:bangumi:{subject_id}"))


def seed_catalog(session: Session) -> None:
    for index, row in enumerate(catalog()):
        identity = work_id(row['subject_id'])
        if session.get(Work, identity) is None:
            session.add(Work(
            id=identity, bangumi_subject_id=row['subject_id'], name=row['name'], name_cn=row['name_cn'],
            summary='勇者一行的冒险结束后，精灵魔法使芙莉莲重新踏上旅途，慢慢理解与人相遇的意义。' if row['subject_id'] == 400602 else '',
            image_url=row['image_url'], air_date=row['date'], score=row['score'], rank=row['rank'],
            metadata_checked_at='2026-10-25T07:00:00Z', created_at=utc_now(),
            ))
            session.flush()
        if session.get(CollectionSnapshot, identity) is None:
            status = 'watching' if index < 12 else 'wish' if index < 17 else 'completed' if index < 19 else None
            session.add(CollectionSnapshot(work_id=identity, present=status is not None, status=status,
                        revision=0, missing_runs=0, confirmed_at=None,
                        bangumi_updated_at=f'2026-10-{25-index:02d}T07:00:00.000000+00:00' if status else None,
                        first_collected_locally_at=utc_now() if status else None))


def read_demo_work(session: Session, identity: str) -> WorkDetail:
    work = get_work(session, identity)
    if identity == DEMO_WORK_ID:
        work.links.tmdb = []
        work.links.tmdb_source = None
        work.links.bangumi = None  # Fictional subject ID must never become an official link.
        return work
    for index, row in enumerate(catalog()):
        if identity != work_id(row['subject_id']):
            continue
        state = ['present', 'absent', 'present', 'unlinked', 'unknown', 'absent'][index % 6]
        work.media = Media(state=state, last_known_state=None, checked_at='2026-10-25T07:00:00Z' if state in {'present', 'absent'} else None, stale=False)
        if row['subject_id'] == 400602 and not work.links.tmdb:
            # Verified public identity for UI reference, not an Emby binding.
            work.links.tmdb = [ExternalLink(label='TMDB · 剧集', url='https://www.themoviedb.org/tv/209867')]
        return work
    return work


def select_cards(session: Session, status: str | None, q: str, media: str, sort: CollectionSort = 'default') -> list[WorkCard]:
    cards = []
    # Explicitly bounded demo catalog. P1/P3 replace this with paginated provider/cache queries.
    ids = [work_id(row['subject_id']) for row in catalog()]
    if sort != 'default':
        ids = session.scalars(select(Work.id).join(CollectionSnapshot)
                              .where(Work.id.in_(ids)).order_by(*collection_order(sort))).all()
    for identity in ids:
        if session.get(Work, identity) is None:
            continue
        work = read_demo_work(session, identity)
        if status and work.collection.status != status:
            continue
        if q.casefold() not in (work.title + ' ' + work.original_title).casefold():
            continue
        effective_media = 'unknown' if work.media.stale else work.media.state
        if media != 'all' and effective_media != media:
            continue
        cards.append(WorkCard.model_validate(work.model_dump()))
    return cards


router = APIRouter(prefix='/api/v1/demo', dependencies=[Depends(require_auth)], tags=['local-demo-only'],
                   responses={code: {'model': ErrorResponse} for code in (403, 404, 409, 422, 500, 503)})
DbSession = Annotated[Session, Depends(get_session)]


class DemoCollectionInput(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    status: CollectionStatus
    expected_revision: int = Field(ge=0)


@router.put('/works/{identity}/collection', response_model=WorkDetail, operation_id='replaceDemoCollection')
def replace_demo_collection(identity: UUID, value: DemoCollectionInput, session: DbSession):
    """Local demo only. Persist a simulated state; never write to Bangumi."""
    identity = str(identity)
    if identity not in {DEMO_WORK_ID, *(work_id(row['subject_id']) for row in catalog())}:
        raise ApiError(404, 'NOT_FOUND', '找不到这个示范条目。')
    get_work(session, identity)
    session.execute(insert(CollectionSnapshot).values(work_id=identity, present=False, status=None,
                    revision=0, missing_runs=0).on_conflict_do_nothing(index_elements=['work_id']))
    row = session.get(CollectionSnapshot, identity)
    result = session.execute(update(CollectionSnapshot).where(
        CollectionSnapshot.work_id == identity, CollectionSnapshot.revision == value.expected_revision,
    ).values(present=True, status=value.status, revision=value.expected_revision + 1,
             bangumi_updated_at=utc_now(), first_collected_locally_at=row.first_collected_locally_at or utc_now()))
    if result.rowcount != 1:
        session.rollback()
        raise ApiError(409, 'REVISION_CONFLICT', '状态已在其他页面改变，请刷新后重试。')
    session.commit()
    return read_demo_work(session, identity)


@router.get('/catalog', response_model=WorkPageResult, operation_id='getDemoCatalog')
def list_catalog(session: DbSession, status: CollectionStatus | None = None,
                 q: str = Query(default='', max_length=200), media: Literal['all', 'present', 'absent'] = 'all',
                 limit: int = Query(default=24, ge=1, le=100), offset: int = Query(default=0, ge=0),
                 sort: CollectionSort = 'default'):
    """Demo only: public subject fixtures with invented collection/media states; no upstream calls."""
    cards = select_cards(session, status, q.strip(), media, sort)
    return WorkPageResult(items=cards[offset:offset + limit], total=len(cards), limit=limit, offset=offset)


@router.get('/recommendations', response_model=WorkPageResult, operation_id='getDemoRecommendations')
def recommendations(session: DbSession):
    cards = select_cards(session, 'wish', '', 'all')
    return WorkPageResult(items=random.sample(cards, min(3, len(cards))), total=len(cards), limit=3, offset=0)
