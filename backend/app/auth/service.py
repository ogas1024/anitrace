from collections import deque
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
from ipaddress import ip_address, ip_network
import secrets
from threading import Lock
import time

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
from fastapi import Request
from sqlalchemy import delete

from app.api.errors import ApiError
from app.config import Settings
from app.db.models import LoginSession

COOKIE_NAME = "anitrace_session"
SESSION_SECONDS = 7 * 24 * 60 * 60
PASSWORD_HASHER = PasswordHasher()


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def timestamp(value: datetime) -> str:
    return value.isoformat(timespec="microseconds").replace("+00:00", "Z")


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def credential_version(settings: Settings) -> str:
    return token_hash(settings.admin_username + "\x00" + settings.password_hash)


def csrf_token(token: str) -> str:
    return hmac.new(token.encode(), b"anitrace-session-csrf-v1", "sha256").hexdigest()


def reject_origin(request: Request) -> None:
    if request.headers.get("origin") != request.app.state.settings.public_origin:
        raise ApiError(403, "CSRF_REJECTED", "请求来源不受信任，请从应用页面重试。")


def reject_auth_mixture(request: Request) -> None:
    authorization = request.headers.get("authorization", "")
    if authorization.split(" ", 1)[0].lower() == "bearer" and COOKIE_NAME in request.cookies:
        raise ApiError(400, "AUTH_METHOD_CONFLICT", "请只使用会话或 Bearer 中的一种认证方式。")


def source_ip(request: Request) -> str:
    peer = request.client.host if request.client else "unknown"
    settings = request.app.state.settings
    try:
        # Only a trusted immediate peer may supply the chain. Walk right-to-left
        # until the first untrusted hop; never trust attacker-prepended entries.
        def trusted(address: str) -> bool:
            return any(ip_address(address) in ip_network(cidr) for cidr in settings.trusted_proxy_cidrs)
        if not trusted(peer):
            return peer
        forwarded = request.headers.get("x-forwarded-for", "")
        if not forwarded or len(forwarded) > 2048:
            return peer
        current = peer
        for hop in reversed(forwarded.split(",")):
            if not trusted(current):
                break
            current = str(ip_address(hop.strip()))
        return current
    except ValueError:
        return peer


class LoginLimiter:
    """Single-process fixed account + per-IP rolling limit, bounded memory."""
    def __init__(self):
        self.account: deque[float] = deque()
        self.sources: dict[str, deque[float]] = {}
        self.lock = Lock()

    def check(self, ip: str) -> None:
        now = time.monotonic()
        with self.lock:
            while self.account and self.account[0] <= now - 60:
                self.account.popleft()
            for key in list(self.sources):
                queue = self.sources[key]
                while queue and queue[0] <= now - 60:
                    queue.popleft()
                if not queue:
                    del self.sources[key]
            queue = self.sources.setdefault(ip, deque())
            if len(self.account) >= 5 or len(queue) >= 5:
                raise ApiError(429, "RATE_LIMITED", "尝试次数过多，请一分钟后再试。")
            self.account.append(now)
            queue.append(now)


def verify_login(request: Request, username: str, password: str) -> None:
    settings = request.app.state.settings
    if not settings.auth_enabled:
        raise ApiError(401, "AUTH_REQUIRED", "请先完成本地管理员初始化。")
    request.app.state.login_limiter.check(source_ip(request))
    # Always do the expensive password check, including for an unknown username.
    try:
        password_valid = PASSWORD_HASHER.verify(settings.password_hash, password)
    except (VerificationError, InvalidHashError):
        password_valid = False
    if not hmac.compare_digest(username.encode(), settings.admin_username.encode()) or not password_valid:
        raise ApiError(401, "INVALID_CREDENTIALS", "账号或密码不正确。")


def create_session(request: Request) -> tuple[str, str]:
    settings = request.app.state.settings
    raw = secrets.token_urlsafe(32)
    now = now_utc()
    with request.app.state.database.sessions() as session:
        session.execute(delete(LoginSession).where(LoginSession.expires_at <= timestamp(now)))
        session.add(LoginSession(token_hash=token_hash(raw), username=settings.admin_username,
                                 credential_version=credential_version(settings), created_at=timestamp(now),
                                 expires_at=timestamp(now + timedelta(seconds=SESSION_SECONDS))))
        session.commit()
    return raw, csrf_token(raw)
