from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.dependencies import get_session, get_work_reader
from app.api.errors import ApiError, ErrorResponse
from app.api.schemas import Health, Resource, ResourceInput, ResourceInspectInput, WorkDetail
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
def get_work(work_id: UUID, session: DbSession, read_work=Depends(get_work_reader)):
    """读取本地条目；不查询或修改 Bangumi，不触发收藏。"""
    return read_work(session, str(work_id))


@private.put("/works/{work_id}/resource", response_model=Resource,
             operation_id="replaceWorkResource")
def replace_resource(work_id: UUID, value: ResourceInput, session: DbSession):
    """替换当前来源、标题、标签与备注；不请求来源网站，不保存版本历史。"""
    return resources.replace_resource(session, str(work_id), value)


@private.post("/resources/inspect", response_model=ResourceInspection, operation_id="inspectResourceTitle")
async def inspect_resource(value: ResourceInspectInput):
    """解析任意来源的标题，或由已支持的站点读取器取标题；只返回建议，不保存。"""
    title = value.title if value.title is not None else await fetch_title(value.source_url)
    return parse_title(title)
