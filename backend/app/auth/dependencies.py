import hmac
from typing import Annotated

from fastapi import Request, Security
from fastapi.security import APIKeyCookie, HTTPAuthorizationCredentials, HTTPBearer

from app.api.errors import ApiError
from app.auth.service import (COOKIE_NAME, credential_version, csrf_token, now_utc,
                              reject_auth_mixture, reject_origin, timestamp, token_hash)
from app.db.models import LoginSession

session_security = APIKeyCookie(name=COOKIE_NAME, scheme_name="SessionCookie", auto_error=False)
bearer_security = HTTPBearer(scheme_name="AgentBearer", auto_error=False,
                             description="Independent AniTrace Agent token; never a Bangumi token.")


def require_browser_session(request: Request,
                            cookie: Annotated[str | None, Security(session_security)] = None) -> str:
    reject_auth_mixture(request)
    if request.headers.get("authorization"):
        raise ApiError(401, "AUTH_REQUIRED", "此认证接口仅接受浏览器会话。")
    return validate_session(request, cookie)


def validate_session(request: Request, cookie: str | None) -> str:
    settings = request.app.state.settings
    if not settings.auth_enabled or not cookie or len(cookie) > 256:
        raise ApiError(401, "AUTH_REQUIRED", "请先登录。")
    database = request.app.state.database
    if not database.is_ready():
        raise ApiError(503, "NOT_CONFIGURED", "数据库尚未就绪。")
    with database.sessions() as session:
        record = session.get(LoginSession, token_hash(cookie))
        if (record is None or record.expires_at <= timestamp(now_utc())
                or record.credential_version != credential_version(settings)
                or record.username != settings.admin_username):
            raise ApiError(401, "AUTH_REQUIRED", "登录已失效，请重新登录。")
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        reject_origin(request)
        if not hmac.compare_digest(request.headers.get("x-csrf-token", "").encode(), csrf_token(cookie).encode()):
            raise ApiError(403, "CSRF_REJECTED", "会话校验失败，请刷新会话后重试。")
    return cookie


def require_auth(request: Request,
                 cookie: Annotated[str | None, Security(session_security)] = None,
                 bearer: Annotated[HTTPAuthorizationCredentials | None, Security(bearer_security)] = None) -> None:
    reject_auth_mixture(request)
    if request.headers.get("authorization"):
        configured = request.app.state.settings.agent_token
        if (not request.app.state.settings.auth_enabled or bearer is None or not configured
                or not hmac.compare_digest(bearer.credentials.encode(), configured.encode())):
            raise ApiError(401, "AUTH_REQUIRED", "访问凭据无效。")
        return
    validate_session(request, cookie)
