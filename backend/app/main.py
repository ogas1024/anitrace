import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from threading import RLock

from app.private_settings import account_settings, connection_settings
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException

from app.api.errors import ApiError, error_response
from app.api.routes import private, public
from app.db.session import Database
from app.config import Settings
from app.auth.service import LoginLimiter


def create_app(database_path: Path | None = None, *, settings: Settings | None = None, bangumi=None, emby=None) -> FastAPI:
    # Explicit paths keep reference/tests inert; the production factory loads
    # only the documented environment configuration, never .env discovery.
    settings = settings or (Settings(data_dir=database_path.parent) if database_path else Settings.from_env())
    if settings.auth_enabled:
        settings = connection_settings(account_settings(settings))
    database = Database(database_path or settings.database_path)

    from app.services.bangumi import Collections
    collections = Collections(database, settings, bangumi)
    from app.services.emby import MediaLibrary
    media = MediaLibrary(database, settings, emby, collections=collections)
    from app.services.emby_watching import EmbyWatching
    emby_watching = EmbyWatching(database, settings, media, collections)
    database.sessions.configure(info={'emby_settings': settings})

    from app.services.association_jobs import AssociationJobs
    association_jobs = AssociationJobs(media)

    @asynccontextmanager
    async def lifespan(_app):
        try:
            if settings.auth_enabled:
                from app.services.lifecycle import recover_startup
                recover_startup(database, settings)
                emby_watching.recover()
                collections.start()
                association_jobs.start()
            yield
        finally:
            media.stop.set()
            association_jobs.close()
            media.close()
            collections.close()
            database.engine.dispose()

    app = FastAPI(title="AniTrace", version="0.6.6", lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)
    app.state.association_jobs = association_jobs
    app.state.media = media
    app.state.emby_watching = emby_watching
    app.state.collections = collections
    app.state.database = database
    app.state.settings = settings
    app.state.connection_gate = asyncio.Lock()
    app.state.active_calls = 0
    app.state.settings_lock = RLock()
    app.state.login_limiter = LoginLimiter()

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request.state.request_id = str(uuid4())
        async with app.state.connection_gate:
            app.state.active_calls += 1
        try:
            response = await call_next(request)
        finally:
            async with app.state.connection_gate:
                app.state.active_calls -= 1
        response.headers["X-Request-ID"] = request.state.request_id
        if request.url.path == '/api' or request.url.path.startswith('/api/'):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(ApiError)
    async def business_error(request: Request, error: ApiError):
        response = error_response(request, error.status, error.code, error.message)
        if error.status == 429:
            response.headers["Retry-After"] = str(getattr(error, "retry_after", 60))
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error):
        # Do not echo rejected input: it might contain a credential-bearing URL.
        fields = {item["loc"][1] if len(item["loc"]) > 1 else item["loc"][0]
                  for item in error.errors() if item.get("loc")}
        message = "请求字段不完整或格式不正确，请检查输入。"
        if "source_url" in fields:
            message = "来源须为无账号密码、无空白字符的完整 HTTP(S) 链接，最长 4096 字符。"
        elif "url" in fields and request.url.path.endswith("/tmdb"):
            message = "请粘贴 themoviedb.org 上的电影、剧集或季页面的完整 HTTPS 网址。"
        elif "note" in fields:
            message = "备注须为文本，最多 2000 字符。"
        elif "tags" in fields:
            message = "标签格式不正确；发布组最多 8 个、每个最多 100 字符，其余请使用支持的选项。"
        elif fields & {"title", "source_title"}:
            message = "标题须为非空白文本，最多 1000 字符。"
        elif "work_id" in fields:
            message = "条目编号格式不正确。"
        return error_response(request, 422, "VALIDATION_ERROR", message)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, error):
        return error_response(request, error.status_code,
                              "NOT_FOUND" if error.status_code == 404 else "HTTP_ERROR",
                              "请求的路径或方法不可用。")

    @app.exception_handler(SQLAlchemyError)
    async def storage_error(request: Request, _error):
        return error_response(request, 503, "STORAGE_UNAVAILABLE", "本地数据暂时不可用，请稍后重试。")

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, _error):
        return error_response(request, 500, "INTERNAL_ERROR", "操作未完成，请记录请求编号以便排查。")

    from app.auth.routes import router as auth_router
    from app.api.foundation import router as foundation_router
    from app.api.connection_settings import router as connection_settings_router
    app.include_router(connection_settings_router)
    app.include_router(auth_router)
    app.include_router(public)
    app.include_router(private)
    from app.api.collections import router as collections_router
    app.include_router(collections_router)
    app.include_router(foundation_router)
    from app.api.media import router as media_router
    app.include_router(media_router)
    from app.api.association_jobs import router as association_router
    app.include_router(association_router)
    from app.api.history import router as history_router
    app.include_router(history_router)
    from app.api.emby_watching import router as emby_watch_router, events
    app.include_router(emby_watch_router)
    app.include_router(events)
    return app
