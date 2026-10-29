from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request

from app.api.collections import EmptyInput
from app.api.errors import ErrorResponse
from app.api.foundation import OperationResult, operation_result
from app.api.schemas import (BindingsInput, BindingsResult, CandidatePage,
    MediaLinkJob, LatestMediaLinkJob, LinkApplyInput, LinkApplyResult)
from app.auth.dependencies import require_auth
from app.db.models import Operation

router = APIRouter(prefix='/api/v1', dependencies=[Depends(require_auth)],
    responses={code: {'model': ErrorResponse} for code in (400, 401, 403, 404, 409, 422, 429, 500, 502, 503)})


@router.post('/media/auto-link', response_model=MediaLinkJob, status_code=202, operation_id='autoLinkMedia')
def start_links(request: Request, value: EmptyInput):
    """从现有 Emby 清单启动完整后台关联；重复启动复用正在运行的任务。"""
    return request.app.state.media.linking.enqueue()


@router.get('/media/auto-link', response_model=LatestMediaLinkJob, operation_id='getLatestMediaLinkJob')
def latest_links(request: Request):
    """读取最近任务及进度，刷新或离开页面不停止后台任务。"""
    return {'job': request.app.state.media.linking.job()}


@router.get('/media/auto-link/{job_id}', response_model=MediaLinkJob, operation_id='getMediaLinkJob')
def link_job(request: Request, job_id: UUID):
    return request.app.state.media.linking.job(str(job_id))


@router.post('/media/link-previews/{preview_id}/apply', response_model=LinkApplyResult, operation_id='applyMediaLinks')
def apply_links(request: Request, preview_id: UUID, value: LinkApplyInput):
    """重新核验后，一次保存用户选择；不覆盖已有绑定，不写 Emby。"""
    return request.app.state.media.apply_links(str(preview_id), value.choices)


@router.get('/media/candidates', response_model=CandidatePage, operation_id='getMediaCandidates')
def candidates(request: Request, work_id: UUID, q: Annotated[str | None, Query(max_length=200)] = None,
               limit: Annotated[int, Query(ge=1, le=100)] = 24, offset: Annotated[int, Query(ge=0)] = 0):
    """只读名称候选；不自动绑定，不读取播放信息。"""
    return request.app.state.media.candidates(str(work_id), q.strip() if q else None, limit, offset)


@router.get('/media/series/{item_id}/seasons', response_model=CandidatePage, operation_id='getMediaSeasons')
def seasons(request: Request, item_id: Annotated[str, Path(pattern=r'^[A-Za-z0-9_-]{1,200}$')],
            limit: Annotated[int, Query(ge=1, le=100)] = 24, offset: Annotated[int, Query(ge=0)] = 0):
    """列出系列的具体季；系列本身不可绑定。"""
    return request.app.state.media.seasons(item_id, limit, offset)


@router.put('/works/{work_id}/bindings', response_model=BindingsResult, operation_id='replaceWorkBindings')
def bindings(request: Request, work_id: UUID, value: BindingsInput):
    """查实服务器、库范围、类型及季身份后事务替换本地绑定；不写 Emby。"""
    return BindingsResult(bindings=request.app.state.media.replace(str(work_id), value.targets))


@router.post('/sync/emby', response_model=OperationResult, status_code=202, operation_id='syncEmby')
def sync(request: Request, value: EmptyInput):
    """合并只读观察任务；完成后重新读取作品才是最终入库结果。"""
    service = request.app.state.media
    key = service.enqueue_sync()
    with service.database.sessions() as session:
        return operation_result(session.get(Operation, key), session)
