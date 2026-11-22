from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Path, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.api.dependencies import get_session
from app.api.errors import ErrorResponse
from app.api.foundation import OperationResult, operation_result
from app.api.schemas import CollectionSort, CollectionStatus, WorkCard, WorkDetail, WorkPageResult
from app.auth.dependencies import require_auth
from app.db.models import CollectionSnapshot, Operation, Work
from app.services.bangumi import card, page

router = APIRouter(prefix='/api/v1', dependencies=[Depends(require_auth)],
    responses={code: {'model': ErrorResponse} for code in (400, 401, 403, 404, 409, 422, 429, 500, 502, 503)})


class CollectionInput(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    status: CollectionStatus
    expected_revision: int = Field(ge=0)


class CollectionResult(BaseModel):
    work: WorkCard
    operation_id: UUID


class Recommendations(BaseModel):
    items: list[WorkCard]
    total: int


class EmptyInput(BaseModel):
    model_config = ConfigDict(extra='forbid')


@router.get('/collections', response_model=WorkPageResult, operation_id='getCollections')
def get_collections(status: CollectionStatus, q: Annotated[str, Query(max_length=200)] = '',
                    media: Literal['all', 'present', 'absent'] = 'all', limit: Annotated[int, Query(ge=1, le=100)] = 24,
                    offset: Annotated[int, Query(ge=0)] = 0, sort: CollectionSort = 'default', session=Depends(get_session)):
    """只读本地完整收藏快照；筛选先于分页。"""
    return page(session, status, q, media, limit, offset, sort)


@router.get('/recommendations', response_model=Recommendations, operation_id='getRecommendations')
def recommendations(limit: Annotated[int, Query(ge=1, le=12)] = 3, session=Depends(get_session)):
    ids = list(session.scalars(select(Work.id).join(CollectionSnapshot).where(
        CollectionSnapshot.present.is_(True), CollectionSnapshot.status == 'wish').order_by(func.random()).limit(limit)))
    return Recommendations(items=[card(session, key) for key in ids], total=len(ids))


@router.get('/search', response_model=WorkPageResult, operation_id='searchWorks')
def search(request: Request, q: Annotated[str, Query(min_length=1, max_length=200)],
           limit: Annotated[int, Query(ge=1, le=50)] = 24, offset: Annotated[int, Query(ge=0)] = 0):
    """官方动画搜索；只缓存作品，不添加收藏。"""
    if not q.strip():
        from app.api.errors import ApiError
        raise ApiError(422, 'VALIDATION_ERROR', '请输入作品名称。')
    return request.app.state.collections.search(q.strip(), limit, offset)


@router.get('/works/by-bangumi/{subject_id}', response_model=WorkDetail, operation_id='getWorkByBangumi')
def by_bangumi(request: Request, subject_id: Annotated[int, Path(gt=0)]):
    """按官方动画条目定位；不自动收藏，不修改远端。"""
    return request.app.state.collections.work_by_subject(subject_id)


@router.post('/sync/bangumi', response_model=OperationResult, status_code=202, operation_id='syncBangumi')
def sync_bangumi(request: Request, value: EmptyInput):
    """合并同类全量只读同步，并确认未决操作；绝不重放写入。"""
    service = request.app.state.collections
    key = service.enqueue_sync()
    with service.database.sessions() as session:
        return operation_result(session.get(Operation, key), session)


@router.post('/operations/{operation_id}/confirm-collection', response_model=OperationResult, operation_id='confirmCollection')
def confirm_collection(request: Request, operation_id: UUID):
    """手动核对这次收藏操作，仅从上游读取该条目。"""
    return request.app.state.collections.confirm_collection(str(operation_id))


@router.put('/works/{work_id}/collection', response_model=CollectionResult, operation_id='setCollection',
            responses={202: {'model': OperationResult}})
def set_collection(request: Request, work_id: UUID, value: CollectionInput,
                   request_key: Annotated[UUID, Header(alias='Idempotency-Key')]):
    """显式修改条目五态；仅上游 type；幂等，写后读回；结果不明返回 202。"""
    status, body = request.app.state.collections.write(str(work_id), value.status, value.expected_revision, str(request_key))
    if status >= 400:
        body = {'error': body['error'] | {'request_id': request.state.request_id}}
    headers = {}
    if status == 429:
        import math
        import time
        provider = request.app.state.collections.require_provider()
        headers['Retry-After'] = str(max(1, math.ceil(getattr(provider, 'cooldown_until', time.monotonic() + 60) - time.monotonic())))
    return JSONResponse(status_code=status, content=body, headers=headers)
