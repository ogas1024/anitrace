from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.api.dependencies import get_session
from app.api.errors import ApiError, ErrorResponse
from app.api.schemas import WorkCard
from app.auth.dependencies import require_auth
from app.db.models import CollectionSnapshot, Operation, Preference, ProviderState

DbSession = Annotated[Session, Depends(get_session)]
router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_auth)],
                   responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 422, 500, 503)})


@router.get('/export', operation_id='exportData', response_class=Response,
            responses={200: {'content': {'application/json': {'schema': {'type': 'object', 'description': 'AniTrace portable export v2; docs/contracts/export-v2.schema.json'}}}},
                       413: {'model': ErrorResponse}})
def export_data(request: Request, session: DbSession):
    from app.services.portability import PortabilityError, encode_document, export_database
    try:
        data = encode_document(export_database(request.app.state.database.path))
    except PortabilityError as error:
        if '20 MiB' in str(error):
            raise ApiError(413, 'EXPORT_TOO_LARGE', '导出超过 20 MiB，请使用离线 SQLite 备份。') from None
        raise ApiError(503, 'EXPORT_UNAVAILABLE', '导出校验失败，请使用离线备份并检查数据。') from None
    return Response(data,
                    media_type='application/json', headers={
                        'Content-Disposition': 'attachment; filename="anitrace-export-v2.json"',
                        'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'})


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    show_ratings: bool


class IntegrationStatus(BaseModel):
    provider: Literal["bangumi", "emby"]
    configured: bool
    state: Literal["not_configured", "ready", "syncing", "error"]
    last_attempt_at: str | None
    last_success_at: str | None
    error_code: str | None
    account_label: str | None
    has_collection_snapshot: bool


class OperationError(BaseModel):
    code: str
    message: str


class MediaSyncSummary(BaseModel):
    checked_targets: int
    present_targets: int
    absent_targets: int
    unknown_targets: int
    unlinked_works: int


class OperationResult(BaseModel):
    id: UUID
    kind: Literal["collection_write", "watch_action", "episode_write", "bangumi_sync", "emby_sync"]
    state: Literal["queued", "running", "succeeded", "failed", "uncertain"]
    created_at: str
    finished_at: str | None
    work: WorkCard | None
    error: OperationError | None
    intent_id: UUID | None = None
    local_result: Literal['saved', 'unchanged', 'pending'] | None = None
    run_id: UUID | None = None
    record_id: UUID | None = None
    episode_results: list['EpisodeResult'] = Field(default_factory=list)
    media_summary: MediaSyncSummary | None = None


from app.api.history_schemas import EpisodeResult
OperationResult.model_rebuild()


def operation_result(operation: Operation | None, session: Session) -> OperationResult:
    if operation is None:
        raise ApiError(404, "NOT_FOUND", "未找到请求记录，请刷新状态后确认。")
    work = None
    if operation.state == 'succeeded' and operation.result_body and operation.result_body.get('work'):
        work = WorkCard.model_validate(operation.result_body['work'])
    elif operation.work_id:
        from app.services.resources import get_work
        detail = get_work(session, operation.work_id)
        work = WorkCard.model_validate(detail.model_dump())
    error = OperationError(code=operation.error_code, message=operation.error_message or "操作未完成。") if operation.error_code else None
    from app.db.models import WatchIntent
    intent = session.get(WatchIntent, operation.id) if operation.kind in {'collection_write', 'watch_action', 'episode_write'} else None
    return OperationResult(id=operation.id, kind=operation.kind, state=operation.state,
        created_at=operation.created_at, finished_at=operation.finished_at, work=work, error=error,
        intent_id=intent.id if intent else None, local_result=intent.local_result if intent else None,
        run_id=intent.run_id if intent else None, record_id=intent.record_id if intent else None,
        episode_results=intent.episode_results if intent else [],
        media_summary=(operation.result_body or {}).get('media_summary') if operation.kind == 'emby_sync' else None)


@router.get("/preferences", response_model=Preferences, operation_id="getPreferences")
def get_preferences(session: DbSession):
    return Preferences(show_ratings=session.get(Preference, 1).show_ratings)


@router.patch("/preferences", response_model=Preferences, operation_id="updatePreferences")
def update_preferences(value: Preferences, session: DbSession):
    session.get(Preference, 1).show_ratings = value.show_ratings
    session.commit()
    return value


@router.get("/integrations", response_model=list[IntegrationStatus], operation_id="getIntegrations")
def get_integrations(request: Request, session: DbSession):
    settings = request.app.state.settings
    output = []
    for provider in ("bangumi", "emby"):
        configured = bool(settings.bangumi_token) if provider == "bangumi" else bool(settings.emby_base_url and settings.emby_token)
        record = session.get(ProviderState, provider)
        active = session.scalar(select(Operation.id).where(Operation.kind == f"{provider}_sync", Operation.state.in_(["queued", "running"])).limit(1))
        # A cached success belongs to the credentials used for that complete scan.
        error_code = (record.error_code or ("NOT_CONNECTED" if not record.last_success_at else None)) if configured else None
        verified_id = settings.bangumi_account_id if provider == 'bangumi' else settings.emby_server_id
        if record.error_code == 'SYNC_REQUIRED' or (verified_id and error_code == 'NOT_CONNECTED'):
            error_code = 'SYNC_REQUIRED'
        if configured and provider == 'bangumi' and record.last_success_at and record.config_fingerprint != request.app.state.collections.fingerprint:
            error_code = 'SYNC_REQUIRED'
        if configured and provider == 'emby' and record.last_success_at and record.config_fingerprint != request.app.state.media.fingerprint:
            error_code = 'SYNC_REQUIRED'
        state = "not_configured" if not configured else "syncing" if active else "error" if error_code else "ready"
        output.append(IntegrationStatus(provider=provider, configured=configured, state=state,
            last_attempt_at=record.last_attempt_at, last_success_at=record.last_success_at,
            error_code=error_code, account_label=record.account_label,
            has_collection_snapshot=provider == 'bangumi' and bool(record.last_success_at or session.scalar(select(CollectionSnapshot.work_id).limit(1)))))
    return output


@router.get("/operations/by-request-key/{request_key}", response_model=OperationResult, operation_id="getOperationByRequestKey")
def get_operation_by_key(request_key: UUID, session: DbSession):
    """只读查询已有本地记录，不启动任务或发送上游写入。"""
    return operation_result(session.scalar(select(Operation).where(Operation.request_key == str(request_key))), session)


@router.get("/operations/{operation_id}", response_model=OperationResult, operation_id="getOperation")
def get_operation(operation_id: UUID, session: DbSession):
    """只读查询已有本地记录，不确认或重放上游操作。"""
    return operation_result(session.get(Operation, str(operation_id)), session)
