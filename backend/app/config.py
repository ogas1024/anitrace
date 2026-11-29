"""Explicit environment configuration; never search for credentials or load .env."""
from dataclasses import dataclass, field
from ipaddress import ip_network
import os
from pathlib import Path
from urllib.parse import urlsplit

from argon2 import extract_parameters, Type
import httpx


class ConfigurationError(ValueError):
    pass


def read_secret(path: str | None, key: str) -> str | None:
    if not path:
        return None
    try:
        with Path(path).open(encoding="utf-8") as stream:
            raw = stream.read(8193)
        value = raw.strip()
    except (OSError, UnicodeError):
        raise ConfigurationError(f"{key} 文件无法读取。") from None
    if not value or len(raw) > 8192 or any(char.isspace() for char in value):
        raise ConfigurationError(f"{key} 文件格式不正确。")
    return value


def origin_url(value: str, *, allow_http: bool = False) -> str:
    try:
        parsed = urlsplit(value)
        valid = (parsed.scheme in ({"http", "https"} if allow_http else {"https"})
                 and parsed.hostname and parsed.username is None and parsed.password is None
                 and parsed.path in {"", "/"} and not parsed.query and not parsed.fragment
                 and not any(c.isspace() or ord(c) < 32 or c == "\\" for c in value))
        parsed.port
    except ValueError:
        valid = False
    if not valid:
        raise ConfigurationError("ANITRACE_PUBLIC_ORIGIN 须为唯一的有效 Origin；production 要求 HTTPS。")
    return value.rstrip("/")


def service_url(value: str | None, key: str) -> str | None:
    if not value:
        return None
    try:
        parsed = urlsplit(value)
        valid = (parsed.scheme in {"http", "https"} and parsed.hostname
                 and parsed.username is None and parsed.password is None
                 and not parsed.query and not parsed.fragment
                 and not any(c.isspace() or ord(c) < 32 or c == "\\" for c in value))
        parsed.port
    except ValueError:
        valid = False
    if not valid:
        raise ConfigurationError(f"{key} 格式不正确。")
    return value.rstrip("/")


def validate_proxy_url(value: str) -> str:
    try:
        url = httpx.URL(value)
        if (url.scheme not in {"http", "https"} or not url.host or url.path != "/"
                or any(c in value for c in "?#\\") or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in value)
                or (url.port is not None and not 1 <= url.port <= 65535)):
            raise ValueError
    except (ValueError, httpx.InvalidURL):
        raise ConfigurationError("请输入有效的 HTTP 或 HTTPS 代理地址，可包含认证信息。") from None
    return value


@dataclass(frozen=True)
class Settings:
    data_dir: Path = Path("/data")
    environment: str = "production"
    public_origin: str = ""
    admin_username: str = ""
    password_hash: str = field(default="", repr=False)
    agent_token: str | None = field(default=None, repr=False)
    bangumi_token: str | None = field(default=None, repr=False)
    bangumi_token_in_settings: bool = False
    bangumi_account_id: str | None = None
    emby_server_id: str | None = None
    bangumi_user_agent: str | None = None
    bangumi_use_env_proxy: bool = False
    # None inherits deployment settings, an empty string explicitly disables proxying.
    bangumi_proxy_url: str | None = field(default=None, repr=False)
    resource_proxy_url: str | None = field(default=None, repr=False)
    emby_base_url: str | None = None
    tmdb_token: str | None = field(default=None, repr=False)
    emby_web_url: str | None = None
    emby_token: str | None = field(default=None, repr=False)
    emby_library_ids: tuple[str, ...] = ()
    emby_watch_server_id: str | None = None
    emby_watch_user_id: str | None = None
    emby_webhook_secret: str | None = field(default=None, repr=False)
    auto_sync: bool = True
    sync_interval_seconds: int = 900
    trusted_proxy_cidrs: tuple[str, ...] = ()

    @property
    def database_path(self) -> Path:
        return self.data_dir / "anitrace.sqlite3"

    @property
    def auth_enabled(self) -> bool:
        return bool(self.password_hash and self.admin_username and self.public_origin)

    @property
    def secure_cookie(self) -> bool:
        return self.environment != "development"

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.environ
        mode = env.get("ANITRACE_ENV", "production")
        if mode not in {"production", "development"}:
            raise ConfigurationError("ANITRACE_ENV 须为 production 或 development。")
        origin = origin_url(env.get("ANITRACE_PUBLIC_ORIGIN", ""), allow_http=mode == "development")
        username = env.get("ANITRACE_ADMIN_USERNAME", "").strip()
        if not username or len(username) > 100 or any(ord(c) < 32 for c in username):
            raise ConfigurationError("须配置有效的 ANITRACE_ADMIN_USERNAME。")
        password_hash = read_secret(env.get("ANITRACE_ADMIN_PASSWORD_HASH_FILE"), "ANITRACE_ADMIN_PASSWORD_HASH_FILE")
        try:
            if password_hash is None or extract_parameters(password_hash).type != Type.ID:
                raise ValueError
        except (ValueError, TypeError):
            raise ConfigurationError("须配置有效的 Argon2id 密码哈希文件。") from None
        agent = read_secret(env.get("ANITRACE_AGENT_TOKEN_FILE"), "ANITRACE_AGENT_TOKEN_FILE")
        # At least 32 random bytes encoded as URL-safe text; generation remains offline.
        if agent is not None and (len(agent) < 43 or not agent.isascii()):
            raise ConfigurationError("Agent token 须为至少 43 字符的高熵 ASCII 值。")
        bangumi = read_secret(env.get("ANITRACE_BANGUMI_TOKEN_FILE"), "ANITRACE_BANGUMI_TOKEN_FILE")
        user_agent = env.get("ANITRACE_BANGUMI_USER_AGENT") or None
        from app.providers.bangumi import validate_ua
        if bangumi and not validate_ua(user_agent):
            raise ConfigurationError("Bangumi 已配置时须提供带开发者标识的 User-Agent。")
        proxy_value = env.get("ANITRACE_BANGUMI_USE_ENV_PROXY", "false").lower()
        if proxy_value not in {"true", "false"}:
            raise ConfigurationError("ANITRACE_BANGUMI_USE_ENV_PROXY 须为 true 或 false。")
        resource_proxy_url = env.get("ANITRACE_RESOURCE_PROXY_URL") or None
        if resource_proxy_url:
            try:
                resource_proxy_url = validate_proxy_url(resource_proxy_url)
            except ConfigurationError as error:
                raise ConfigurationError(f"ANITRACE_RESOURCE_PROXY_URL：{error}") from None
        emby_base = service_url(env.get("ANITRACE_EMBY_BASE_URL"), "ANITRACE_EMBY_BASE_URL")
        emby_web = env.get("ANITRACE_EMBY_WEB_URL") or None
        if emby_web:
            from app.services.work_links import safe_browser_url
            probe = emby_web.replace('{item_id}', 'item').replace('{server_id}', 'server')
            if not safe_browser_url(probe) or ('{' in probe or '}' in probe):
                raise ConfigurationError('ANITRACE_EMBY_WEB_URL 须为无凭据的浏览器地址或已核对的对象链接模板。')
        emby_token = read_secret(env.get("ANITRACE_EMBY_TOKEN_FILE"), "ANITRACE_EMBY_TOKEN_FILE")
        if bool(emby_base) != bool(emby_token):
            raise ConfigurationError("Emby API 地址与凭据须同时配置或同时留空。")
        watch_server = env.get('ANITRACE_EMBY_WATCH_SERVER_ID') or None
        watch_user = env.get('ANITRACE_EMBY_WATCH_USER_ID') or None
        webhook_secret = read_secret(env.get('ANITRACE_EMBY_WEBHOOK_SECRET_FILE'), 'ANITRACE_EMBY_WEBHOOK_SECRET_FILE')
        import re
        if bool(watch_server) != bool(watch_user) or any(
                value and not re.fullmatch(r'[A-Za-z0-9_-]{1,200}', value) for value in (watch_server, watch_user)):
            raise ConfigurationError('Emby 观看采集须同时指定有效的服务器与用户 ID。')
        if (watch_server and not emby_token) or (webhook_secret and (not watch_server or len(webhook_secret) < 43 or not webhook_secret.isascii())):
            raise ConfigurationError('Webhook 须配置 Emby 观看身份与至少 43 字符的独立高熵 ASCII 秘密。')
        if webhook_secret and webhook_secret in {agent, bangumi, emby_token}:
            raise ConfigurationError('Webhook 秘密不得复用 Agent 或外部服务令牌。')
        sync_value = env.get("ANITRACE_AUTO_SYNC", "true").lower()
        if sync_value not in {"true", "false"}:
            raise ConfigurationError("ANITRACE_AUTO_SYNC 须为 true 或 false。")
        try:
            interval = int(env.get("ANITRACE_SYNC_INTERVAL_SECONDS", "900"))
            if interval < 1:
                raise ValueError
            cidrs = tuple(part.strip() for part in env.get("ANITRACE_TRUSTED_PROXY_CIDRS", "").split(",") if part.strip())
            for cidr in cidrs:
                ip_network(cidr)
        except ValueError:
            raise ConfigurationError("同步间隔或可信代理 CIDR 格式不正确；不允许 *。") from None
        return cls(data_dir=Path(env.get("ANITRACE_DATA_DIR", "/data")).resolve(), environment=mode,
                   public_origin=origin, admin_username=username, password_hash=password_hash,
                   agent_token=agent, bangumi_token=bangumi, bangumi_user_agent=user_agent, bangumi_use_env_proxy=proxy_value == "true",
                   resource_proxy_url=resource_proxy_url,
                   tmdb_token=read_secret(env.get("ANITRACE_TMDB_TOKEN_FILE"), "ANITRACE_TMDB_TOKEN_FILE"),
                   emby_base_url=emby_base, emby_web_url=emby_web, emby_token=emby_token,
                   emby_library_ids=tuple(x.strip() for x in env.get("ANITRACE_EMBY_LIBRARY_IDS", "").split(",") if x.strip()),
                   emby_watch_server_id=watch_server, emby_watch_user_id=watch_user, emby_webhook_secret=webhook_secret,
                   auto_sync=sync_value == "true", sync_interval_seconds=interval, trusted_proxy_cidrs=cidrs)
