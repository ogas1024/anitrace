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
from app.services import history_imports
from app.api import emby_watch_schemas as emby_dto
from app.db.models import EmbyWatchPreview

router = APIRouter(prefix='/api/v1', dependencies=[Depends(require_auth)],
    responses={code: {'model': ErrorResponse} for code in (401, 403, 404, 409, 422, 429, 502, 503)})
Key = Annotated[UUID, Header(alias='Idempotency-Key')]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


@router.post('/history/imports', response_model=dto.ImportPreview | dto.ImportResult | emby_dto.ImportPreview | emby_dto.ImportResult, operation_id='importHistory')
def import_history(request: Request, value: dto.ImportInput,
                   request_key: Annotated[UUID | None, Header(alias='Idempotency-Key')] = None):
    if value.source == 'emby':
        service = request.app.state.emby_watching
        if value.mode == 'preview':
            return service.preview()
        if request_key is None:
            raise ApiError(422, 'VALIDATION_ERROR', '应用导入需要 Idempotency-Key。')
        return service.apply_preview(value.preview_id, str(request_key))
    if value.mode == 'preview':
        return history_imports.preview(request.app.state.database, request.app.state.collections)
    if request_key is None:
        raise ApiError(422, 'VALIDATION_ERROR', '应用导入需要 Idempotency-Key。')
    return history_imports.apply(request.app.state.database, request.app.state.collections, value.preview_id, str(request_key))


@router.get('/history/imports/{preview_id}', response_model=dto.ImportPreview | emby_dto.ImportPreview, operation_id='getHistoryImportPreview')
def import_preview(request: Request, preview_id: UUID, limit: Limit = 24, offset: Offset = 0):
    with request.app.state.database.sessions() as session:
        if session.get(EmbyWatchPreview, str(preview_id)):
            return request.app.state.emby_watching.read_preview(str(preview_id), limit, offset)
    return history_imports.read(request.app.state.database, request.app.state.collections, str(preview_id), limit, offset)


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
             time: Literal['known', 'unknown'] = 'known', standalone: bool = False, episodes_only: bool = False, from_date: DateFilter | None = None,
             to_date: DateFilter | None = None, timezone: str = 'UTC', limit: Limit = 24,
             offset: Offset = 0, session=Depends(get_session)):
    try:
        dto.valid_zone(timezone)
    except ValueError:
        raise ApiError(422, 'VALIDATION_ERROR', '请选择有效的 IANA 时区。') from None
    return history.timeline(session, work_id=str(work_id) if work_id else None,
        run_id=str(run_id) if run_id else None, time_group=time,
        from_date=from_date, to_date=to_date, timezone=timezone, limit=limit, offset=offset, standalone=standalone, episodes_only=episodes_only)


@router.get('/timeline/calendar', response_model=dto.HistoryCalendar, operation_id='getHistoryCalendar')
def calendar(from_date: DateFilter, to_date: DateFilter, timezone: str = 'UTC', session=Depends(get_session)):
    try:
        dto.valid_zone(timezone)
    except ValueError:
        raise ApiError(422, 'VALIDATION_ERROR', '请选择有效的 IANA 时区。') from None
    return history.calendar_days(session, from_date, to_date, timezone)


@router.get('/works/{work_id}/watching', response_model=dto.Watching, operation_id='getWatching')
def watching(work_id: UUID, limit: Limit = 24, offset: Offset = 0, session=Depends(get_session)):
    return history.watching(session, str(work_id), limit, offset)


@router.get('/works/{work_id}/viewings', response_model=dto.Viewings, operation_id='getViewings')
def viewings(work_id: UUID, limit: Limit = 24, offset: Offset = 0, session=Depends(get_session)):
    return history.viewings(session, str(work_id), limit, offset)


@router.post('/works/{work_id}/watch-records', response_model=dto.MutationResult, status_code=201,
             operation_id='createWatchRecord', responses={200: {'model': dto.MutationResult}})
def create_record(request: Request, work_id: UUID, value: dto.RecordInput, request_key: Key):
    """本地事实先保存；可选的章节写回独立报告，不回滚历史。"""
    return change(request, 'record', work_id, value, request_key)


def remote_response(request, status, body):
    if status >= 400:
        body = {'error': body['error'] | {'request_id': request.state.request_id}}
    headers = {}
    if status == 429:
        import math
        import time
        provider = request.app.state.collections.require_provider()
        headers['Retry-After'] = str(max(1, math.ceil(getattr(provider, 'cooldown_until', time.monotonic() + 60) - time.monotonic())))
    return JSONResponse(status_code=status, content=body, headers=headers)


@router.post('/works/{work_id}/watch-actions', response_model=dto.ActionResult,
             operation_id='watchAction', responses={202: {'model': dto.ActionResult}})
def watch_action(request: Request, work_id: UUID, value: dto.ActionInput, request_key: Key):
    status, body = request.app.state.collections.watching.action(str(work_id), value, str(request_key))
    return remote_response(request, status, body)


@router.get('/works/{work_id}/episodes', response_model=dto.Episodes, operation_id='getEpisodes')
def episodes(request: Request, work_id: UUID, run_id: UUID | None = None,
             limit: Annotated[int, Query(ge=1, le=200)] = 100, offset: Offset = 0, refresh: bool = False):
    return request.app.state.collections.watching.episodes(str(work_id), run_id=str(run_id) if run_id else None,
        limit=limit, offset=offset, refresh=refresh)


@router.put('/works/{work_id}/episode-collection', response_model=dto.ActionResult,
            operation_id='setEpisodeCollection', responses={202: {'model': dto.ActionResult}})
def episode_collection(request: Request, work_id: UUID, value: dto.EpisodeInput, request_key: Key):
    status, body = request.app.state.collections.watching.episode_write(str(work_id), value, str(request_key))
    return remote_response(request, status, body)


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


@router.post('/works/{work_id}/episode-undo', response_model=dto.MutationResult, operation_id='undoEpisodeRecords')
def undo_episode(request: Request, work_id: UUID, value: dto.EpisodeUndoInput, request_key: Key):
    """撤销此轮／独立范围的明确集记录；远端状态是另一个可确认的动作。"""
    return change(request, 'undo_episode', work_id, value, request_key)
