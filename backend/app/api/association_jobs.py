from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api.collections import EmptyInput
from app.api.errors import ApiError
from app.auth.dependencies import require_auth
from app.db.models import AssociationJob, CollectionSnapshot, MediaBinding, Work
from app.providers.tmdb import work_target

Kind = Literal['tmdb', 'emby']
router = APIRouter(prefix='/api/v1/association-jobs', dependencies=[Depends(require_auth)])


class ScheduleInput(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    interval_days: int = Field(ge=1, le=365)
    search_enabled: bool | None = None


class JobView(BaseModel):
    kind: Kind
    interval_days: int
    state: Literal['idle', 'running', 'succeeded', 'failed']
    attempted_at: str | None
    succeeded_at: str | None
    message: str | None
    search_enabled: bool
    configured: bool


class Suggestion(BaseModel):
    target: str
    title: str
    date: str | None


class SuggestedWork(BaseModel):
    work_id: str
    title: str
    choices: list[Suggestion]


def view(job, settings):
    return JobView(kind=job.kind, interval_days=job.interval_days, state=job.state,
                   attempted_at=job.attempted_at, succeeded_at=job.succeeded_at, message=job.message,
                   search_enabled=job.search_enabled,
                   configured=bool(settings.tmdb_token if job.kind == 'tmdb' else settings.emby_token))


@router.get('', response_model=list[JobView], operation_id='getAssociationJobs')
def list_jobs(request: Request):
    with request.app.state.database.sessions() as db:
        return [view(job, request.app.state.settings) for job in db.scalars(select(AssociationJob).order_by(AssociationJob.kind))]


@router.get('/tmdb/suggestions', response_model=list[SuggestedWork], operation_id='getTmdbSuggestions')
def suggestions(request: Request):
    with request.app.state.database.sessions() as db:
        works = db.scalars(select(Work).join(CollectionSnapshot).where(
            CollectionSnapshot.present.is_(True), Work.tmdb_suggestions.is_not(None),
            ~select(MediaBinding.id).where(MediaBinding.work_id == Work.id, MediaBinding.tmdb_id.is_not(None)).exists()))
        return [SuggestedWork(work_id=work.id, title=work.name_cn or work.name, choices=work.tmdb_suggestions)
                for work in works if work.tmdb_suggestions and not work_target(work)]


@router.put('/{kind}', response_model=JobView, operation_id='setAssociationSchedule')
def set_schedule(kind: Kind, value: ScheduleInput, request: Request):
    if value.search_enabled and (kind != 'tmdb' or not request.app.state.settings.tmdb_token):
        raise ApiError(422, 'NOT_CONFIGURED', '请先配置 TMDB 官方搜索的读取凭据。')
    with request.app.state.database.sessions.begin() as db:
        job = db.get(AssociationJob, kind)
        job.interval_days = value.interval_days
        if value.search_enabled is not None:
            job.search_enabled = value.search_enabled
        return view(job, request.app.state.settings)


@router.post('/{kind}/run', response_model=JobView, status_code=202, operation_id='runAssociationJob')
def run_job(kind: Kind, value: EmptyInput, request: Request):
    request.app.state.association_jobs.enqueue(kind)
    with request.app.state.database.sessions() as db:
        return view(db.get(AssociationJob, kind), request.app.state.settings)
