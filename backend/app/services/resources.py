from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.api.errors import ApiError
from app.api.schemas import Collection, Media, Resource, ResourceInput, WorkDetail
from app.db.models import CollectionSnapshot, ResourceNote, Work
from app.services.work_links import build_work_links


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def require_work(session: Session, work_id: str) -> Work:
    work = session.get(Work, work_id)
    if work is None:
        raise ApiError(404, "NOT_FOUND", "找不到这个条目。")
    return work


def resource_view(row: ResourceNote | None) -> Resource:
    if row is None:
        return Resource(source_url=None, note="", updated_at=None)
    return Resource(source_url=row.source_url, note=row.note, source_title=row.source_title,
                    tags=row.tags, updated_at=row.updated_at)


def get_work(session: Session, work_id: str) -> WorkDetail:
    work = require_work(session, work_id)
    snapshot = session.get(CollectionSnapshot, work_id)
    media = Media(state="unlinked", last_known_state=None, checked_at=None, stale=False)
    return WorkDetail(
        id=work.id, bangumi_subject_id=work.bangumi_subject_id,
        title=work.name_cn or work.name, original_title=work.name,
        image_url=work.image_url, air_date=work.air_date, summary=work.summary,
        score=work.score, rank=work.rank,
        collection=Collection(
            present=snapshot.present if snapshot else False,
            status=snapshot.status if snapshot else None,
            revision=snapshot.revision if snapshot else 0,
        ),
        # P3 has no implementation yet: this example has no media bindings.
        # Replace this assembly with persisted bindings/observations in P3.
        media=media,
        bindings=[], resource=resource_view(session.get(ResourceNote, work_id)),
        links=build_work_links(work.bangumi_subject_id, [], media),
    )


def replace_resource(session: Session, work_id: str, value: ResourceInput) -> Resource:
    require_work(session, work_id)
    row = session.get(ResourceNote, work_id)
    if row is None:
        row = ResourceNote(work_id=work_id)
        session.add(row)
    row.source_url, row.note, row.updated_at = value.source_url, value.note, utc_now()
    row.source_title, row.tags = value.source_title, value.tags.model_dump()
    session.commit()  # One local transaction; no provider calls or history table.
    return resource_view(row)
