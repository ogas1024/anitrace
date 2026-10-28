import hmac
import json
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request, Security
from fastapi.security import APIKeyHeader
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from app.api.errors import ApiError, ErrorResponse
from app.api import emby_watch_schemas as dto
from app.auth.dependencies import require_auth
from app.auth.service import COOKIE_NAME
from app.services.emby_watching import view
from app.db.models import EmbyWatchEvidence, WatchRecord
from app.api.history_schemas import Record
from app.services.history import require, output
from sqlalchemy import select

router = APIRouter(prefix='/api/v1', dependencies=[Depends(require_auth)],
    responses={code: {'model': ErrorResponse} for code in (401, 403, 409, 422, 503)})
events = APIRouter(prefix='/api/v1', responses={code: {'model': ErrorResponse} for code in (401, 403, 409, 413, 415, 422, 503)})
secret_header = APIKeyHeader(name='X-AniTrace-Emby-Secret', scheme_name='EmbyWebhookSecret', auto_error=False)


def source_auth(request: Request, secret: Annotated[str | None, Security(secret_header)] = None):
    expected = request.app.state.settings.emby_webhook_secret
    if (not expected or not secret or len(secret) > 8192 or request.headers.get('authorization')
            or request.cookies.get(COOKIE_NAME) or request.url.query
            or not hmac.compare_digest(secret.encode(), expected.encode())):
        raise ApiError(401, 'SOURCE_AUTH_REQUIRED', '需要独立的 Emby 来源认证。')
    if not request.app.state.database.is_ready():
        raise ApiError(503, 'NOT_CONFIGURED', '数据库尚未就绪。')


@events.post('/integrations/emby/events', dependencies=[Depends(source_auth)], status_code=202,
    operation_id='receiveEmbyEvent')
async def receive(request: Request, background: BackgroundTasks):
    if request.headers.get('content-type', '').split(';')[0].strip().lower() != 'application/json':
        raise ApiError(415, 'CONTENT_TYPE_REQUIRED', '事件须使用 application/json。')
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 65536:
            raise ApiError(413, 'PAYLOAD_TOO_LARGE', '事件超过大小上限。')
        raw.extend(chunk)
    try:
        value = dto.EventInput.model_validate(json.loads(raw))
    except (ValueError, UnicodeError, ValidationError, RecursionError):
        raise ApiError(422, 'VALIDATION_ERROR', 'Emby 事件字段不完整或格式不正确。') from None
    service = request.app.state.emby_watching
    key, fresh = await run_in_threadpool(service.receive, value)
    if fresh:
        background.add_task(service.process, key, allow_remote=True)
    return {'accepted': True, 'evidence_id': key, 'duplicate': not fresh}


@router.get('/emby/watching', response_model=dto.Status, operation_id='getEmbyWatching')
def status(request: Request):
    return request.app.state.emby_watching.status()


@router.put('/emby/watching', response_model=dto.Status, operation_id='setEmbyWatching')
def preferences(request: Request, value: dto.PreferenceInput):
    return request.app.state.emby_watching.preferences(value)


@router.get('/works/{work_id}/emby-watch-items', operation_id='getEmbyWatchItems')
def items(request: Request, work_id: UUID):
    with request.app.state.media.lock:
        values, _ = request.app.state.emby_watching.media_items(str(work_id))
    return {'items': values}


@router.get('/works/{work_id}/emby-watch-mappings', response_model=list[dto.Mapping], operation_id='getEmbyWatchMappings')
def mappings(request: Request, work_id: UUID):
    return request.app.state.emby_watching.list_mappings(str(work_id))


@router.put('/works/{work_id}/emby-watch-mappings', response_model=dto.Mapping, operation_id='setEmbyWatchMapping')
def mapping(request: Request, work_id: UUID, value: dto.MappingInput):
    return request.app.state.emby_watching.save_mapping(str(work_id), value)


@router.get('/emby/evidence', response_model=dto.EvidencePage, operation_id='getEmbyEvidence')
def evidence(request: Request, work_id: UUID | None = None, state: Literal['pending', 'recorded', 'ignored', 'queued'] = 'pending',
             limit: Annotated[int, Query(ge=1, le=100)] = 24, offset: Annotated[int, Query(ge=0)] = 0):
    return request.app.state.emby_watching.page(str(work_id) if work_id else None, state, limit, offset)


@router.post('/emby/evidence/{evidence_id}/resolve', response_model=dto.Evidence, operation_id='resolveEmbyEvidence')
def resolve(request: Request, evidence_id: UUID, value: dto.ResolveInput):
    return request.app.state.emby_watching.resolve(str(evidence_id), value)


@router.get('/emby/evidence/{evidence_id}/records', response_model=list[Record], operation_id='getEmbyEvidenceRecords')
def records(request: Request, evidence_id: UUID):
    with request.app.state.database.sessions() as session:
        row = require(session, EmbyWatchEvidence, str(evidence_id))
        query = select(WatchRecord).where(WatchRecord.work_id == row.work_id, WatchRecord.retracted.is_(False))
        if row.episode_ids:
            query = query.where(WatchRecord.episode_id.in_(row.episode_ids))
        else:
            query = query.where(WatchRecord.kind == 'work_completed')
        return [output(r) for r in session.scalars(query.order_by(WatchRecord.recorded_at.desc()).limit(100))]
