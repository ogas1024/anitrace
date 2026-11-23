"""Browser-only, read-verified service credential rotation for a single instance."""
from contextlib import ExitStack
from dataclasses import replace
import hashlib
import time
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from app.api.errors import ApiError
from app.auth.dependencies import require_browser_session, validate_session
from app.config import ConfigurationError, service_url
from app.db.models import MediaBinding, Operation, ProviderState
from app.private_settings import write_override
from app.providers.bangumi import Bangumi, validate_ua
from app.providers.emby import Emby
from app.services.media_state import fingerprint

router = APIRouter(prefix="/api/v1/integrations")


class CredentialInput(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    token: str = Field(min_length=1, max_length=8192, pattern=r"^[!-~]+$")


class EmbyInput(CredentialInput):
    base_url: str = Field(min_length=1, max_length=2048)


class VerifiedConnection(BaseModel):
    provider: Literal["bangumi", "emby"]
    identity: str
    label: str


def busy():
    return ApiError(409, "BUSY", "服务正在处理其他请求，请稍后再保存。")


def activate(request, raw, kind, candidate, verified, changes):
    state = request.app.state
    with state.settings_lock, ExitStack() as locks:
        validate_session(request, raw)
        for lock in (state.media.queue_lock, state.collections.queue_lock, state.media.lock, state.collections.lock):
            if not lock.acquire(blocking=False):
                raise busy()
            locks.callback(lock.release)
        identity_key = "bangumi_account_id" if kind == "bangumi" else "emby_server_id"
        settings = replace(state.settings, **{identity_key: verified.identity}, **changes)
        service = state.collections if kind == "bangumi" else state.media
        with state.database.sessions() as db:
            if db.scalar(select(Operation.id).where(Operation.state.in_(["queued", "running"])).limit(1)):
                raise busy()
            identities = {db.get(ProviderState, kind).identity, getattr(state.settings, identity_key)}
            if kind == "emby":
                identities.add(settings.emby_watch_server_id)
                identities.update(db.scalars(select(MediaBinding.emby_server_id).distinct()))
            if identities - {None, verified.identity}:
                raise ApiError(409, "IDENTITY_CHANGED", "服务身份与现有资料不一致。切换账号或服务器请使用独立数据目录。")
        write_override(settings.data_dir / f"{kind}.json", dict(identity=verified.identity, **changes))
        previous = service.provider
        state.settings = state.media.settings = state.collections.settings = state.emby_watching.settings = settings
        state.database.sessions.configure(info={"emby_settings": settings})
        service.provider = candidate
        if kind == "bangumi":
            service.fingerprint = hashlib.sha256(settings.bangumi_token.encode()).hexdigest()
        else:
            service.fingerprint = fingerprint(settings)
        state.media.link_previews.clear()
        if previous:
            previous.close()
    if service.worker is None:
        service.start()


async def save(request, raw, kind, candidate, probe, changes):
    active = False
    try:
        identity, label = await run_in_threadpool(probe)
        verified = VerifiedConnection(provider=kind, identity=identity, label=label)
        # Finish in-flight foreground calls before replacing their HTTP client.
        # A long-running call or background operation can be retried by the user.
        async with request.app.state.connection_gate:
            if request.app.state.active_calls != 1:
                raise busy()
            await run_in_threadpool(activate, request, raw, kind, candidate, verified, changes)
            active = True
        return verified
    finally:
        if not active and candidate is not request.app.state.collections.provider and candidate is not request.app.state.media.provider:
            candidate.close()


@router.put("/bangumi/credentials", response_model=VerifiedConnection, operation_id="configureBangumi")
async def configure_bangumi(value: CredentialInput, raw: Annotated[str, Depends(require_browser_session)], request: Request):
    settings = request.app.state.settings
    ua = settings.bangumi_user_agent or "ogas/AniTrace (https://github.com/ogas1024/AniTrace)"
    if not validate_ua(ua):
        raise ApiError(422, "INVALID_UA", "部署中的 Bangumi User-Agent 格式不正确。")
    if value.token in {settings.emby_webhook_secret, settings.agent_token}:
        raise ApiError(422, "INVALID_TOKEN", "请使用该服务独立签发的令牌。")
    candidate = Bangumi(value.token, ua, use_env_proxy=settings.bangumi_use_env_proxy)
    def probe():
        me = candidate.me(deadline=time.monotonic() + 10)
        return str(me.id), me.username
    return await save(request, raw, "bangumi", candidate, probe,
                      {"bangumi_token": value.token, "bangumi_user_agent": ua})


@router.put("/emby/credentials", response_model=VerifiedConnection, operation_id="configureEmby")
async def configure_emby(value: EmbyInput, raw: Annotated[str, Depends(require_browser_session)], request: Request):
    try:
        url = service_url(value.base_url, "Emby 地址")
    except ConfigurationError:
        raise ApiError(422, "INVALID_URL", "请输入完整的 HTTP(S) 服务器地址，移除账号密码、查询参数和片段。") from None
    settings = request.app.state.settings
    if value.token in {settings.emby_webhook_secret, settings.agent_token, settings.bangumi_token}:
        raise ApiError(422, "INVALID_TOKEN", "请使用 Emby 独立签发的 API Key。")
    candidate = Emby(url, value.token, settings.emby_library_ids)
    def probe():
        with candidate.budget(seconds=10, attempts=2):
            server = candidate.server()
            candidate.libraries()
        return server.Id, server.ServerName or server.Id
    return await save(request, raw, "emby", candidate, probe, {"emby_token": value.token, "emby_base_url": url})

class ConnectionConfiguration(BaseModel):
    bangumi_in_settings: bool
    emby_in_settings: bool
    emby_base_url: str | None


@router.get("/configuration", response_model=ConnectionConfiguration, operation_id="getConnectionConfiguration")
def configuration(request: Request, _: Annotated[str, Depends(require_browser_session)]):
    settings = request.app.state.settings
    return ConnectionConfiguration(bangumi_in_settings=settings.bangumi_account_id is not None,
        emby_in_settings=settings.emby_server_id is not None, emby_base_url=settings.emby_base_url)
