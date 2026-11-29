from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.dependencies import get_session, get_work_reader
from app.api.errors import ApiError, ErrorResponse
from app.api.schemas import Health, Resource, ResourceInput, ResourceInspectInput, TmdbLinkInput, WorkDetail, WorkLinks
from app.auth.dependencies import require_auth
from app.providers.resource_pages import fetch_title
from app.resources.parser import parse_title
from app.resources.tags import ResourceInspection
from app.services import resources

DbSession = Annotated[Session, Depends(get_session)]
public = APIRouter(prefix="/api/v1")
private = APIRouter(
    prefix="/api/v1", dependencies=[Depends(require_auth)],
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 422, 500, 502, 503)},
)


@public.get("/health", response_model=Health, operation_id="getHealth",
            responses={503: {"model": ErrorResponse}})
def health(request: Request):
    if not request.app.state.database.is_ready():
        raise ApiError(503, "NOT_CONFIGURED", "数据库尚未就绪。")
    return Health(status="ok")


@private.get("/openapi.json", include_in_schema=False)
def openapi(request: Request):
    return request.app.openapi()


@private.get("/works/{work_id}", response_model=WorkDetail, operation_id="getWork")
def get_work(request: Request, work_id: UUID, session: DbSession, read_work=Depends(get_work_reader)):
    """读取缓存详情；已配置时按需补齐官方元数据，不自动收藏。"""
    detail = read_work(session, str(work_id))
    if request.app.state.settings.auth_enabled and request.app.state.settings.bangumi_token:
        session.rollback()  # Release the read transaction before external I/O.
        return request.app.state.collections.work_by_subject(detail.bangumi_subject_id)
    return detail


@private.put("/works/{work_id}/tmdb", response_model=WorkLinks, operation_id="setWorkTmdbLink")
def set_work_tmdb(work_id: UUID, value: TmdbLinkInput, session: DbSession):
    """保存 TMDB 链接修正，或以 null 恢复自动匹配。"""
    work = resources.require_work(session, str(work_id))
    work.tmdb_override = value.url
    session.flush()
    links = resources.get_work(session, str(work_id)).links
    session.commit()
    return links


@private.put("/works/{work_id}/resource", response_model=Resource,
             operation_id="replaceWorkResource")
def replace_resource(work_id: UUID, value: ResourceInput, session: DbSession):
    """替换当前来源、标题、标签与备注；不请求来源网站，不保存版本历史。"""
    return resources.replace_resource(session, str(work_id), value)


@private.post("/resources/inspect", response_model=ResourceInspection, operation_id="inspectResourceTitle")
async def inspect_resource(value: ResourceInspectInput, request: Request):
    """解析任意来源的标题，或由已支持的站点读取器取标题；只返回建议，不保存。"""
    if value.title is not None:
        return parse_title(value.title)
    title = await fetch_title(value.source_url, proxy_url=request.app.state.settings.resource_proxy_url)
    return parse_title(title)
