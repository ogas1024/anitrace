from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import JSONResponse
from pydantic import AfterValidator, Field

from app.api.dependencies import get_session
from app.api.errors import ApiError, ErrorResponse
from app.api import history_schemas as dto
from app.auth.dependencies import require_auth
from app.services import history

router = APIRouter(prefix='/api/v1', dependencies=[Depends(require_auth)],
    responses={code: {'model': ErrorResponse} for code in (401, 403, 404, 409, 422, 429, 502, 503)})
Key = Annotated[UUID, Header(alias='Idempotency-Key')]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


def valid_date(value):
    if date.fromisoformat(value).isoformat() != value:
        raise ValueError('Expected YYYY-MM-DD')
    return value


DateFilter = Annotated[str, AfterValidator(valid_date), Field(json_schema_extra={'format': 'date'})]


def change(request, action, target, value, key):
    status, body = history.mutate(request.app.state.database, request.app.state.collections,
                                  action, str(target), value, str(key))
    return JSONResponse(status_code=status, content=body)


@router.get('/timeline', response_model=dto.Timeline, operation_id='getTimeline')
def timeline(work_id: UUID | None = None, run_id: UUID | None = None,
             time: Literal['known', 'unknown'] = 'known', from_date: DateFilter | None = None,
             to_date: DateFilter | None = None, timezone: str = 'UTC', limit: Limit = 24,
             offset: Offset = 0, session=Depends(get_session)):
    try:
        dto.valid_zone(timezone)
    except ValueError:
        raise ApiError(422, 'VALIDATION_ERROR', '请选择有效的 IANA 时区。') from None
    return history.timeline(session, work_id=str(work_id) if work_id else None,
        run_id=str(run_id) if run_id else None, time_group=time,
        from_date=from_date, to_date=to_date, timezone=timezone, limit=limit, offset=offset)


@router.get('/works/{work_id}/watching', response_model=dto.Watching, operation_id='getWatching')
def watching(work_id: UUID, limit: Limit = 24, offset: Offset = 0, session=Depends(get_session)):
    return history.watching(session, str(work_id), limit, offset)


@router.post('/works/{work_id}/watch-records', response_model=dto.MutationResult, status_code=201,
             operation_id='createWatchRecord', responses={200: {'model': dto.MutationResult}})
def create_record(request: Request, work_id: UUID, value: dto.RecordInput, request_key: Key):
    """保存本地明确观看事实；H01 不提供章节写回。"""
    return change(request, 'record', work_id, value, request_key)


@router.put('/works/{work_id}/watch-baseline', response_model=dto.MutationResult,
            operation_id='setWatchBaseline', responses={201: {'model': dto.MutationResult}})
def set_baseline(request: Request, work_id: UUID, value: dto.BaselineInput, request_key: Key):
    return change(request, 'baseline', work_id, value, request_key)


@router.patch('/watch-records/{record_id}', response_model=dto.MutationResult, operation_id='updateWatchRecord')
def patch_record(request: Request, record_id: UUID, value: dto.RecordPatch, request_key: Key):
    return change(request, 'patch_record', record_id, value, request_key)


@router.post('/watch-records/{record_id}/retract', response_model=dto.MutationResult, operation_id='retractWatchRecord')
def retract_record(request: Request, record_id: UUID, value: dto.RetractInput, request_key: Key):
    return change(request, 'retract', record_id, value, request_key)


@router.patch('/watch-runs/{run_id}', response_model=dto.MutationResult, operation_id='updateWatchRun')
def patch_run(request: Request, run_id: UUID, value: dto.RunPatch, request_key: Key):
    return change(request, 'patch_run', run_id, value, request_key)


@router.put('/works/{work_id}/resume-point', response_model=dto.MutationResult,
            operation_id='setResumePoint', responses={201: {'model': dto.MutationResult}})
def set_resume(request: Request, work_id: UUID, value: dto.ResumeInput, request_key: Key):
    return change(request, 'resume', work_id, value, request_key)
