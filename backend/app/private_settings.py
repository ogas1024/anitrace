"""Owner-only settings overrides in the persistent instance directory."""
from dataclasses import replace
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from argon2 import extract_parameters, Type

from app.config import ConfigurationError, Settings, validate_proxy_url


def read_override(path: Path) -> dict | None:
    try:
        with path.open(encoding="utf-8") as stream:
            value = json.load(stream)
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        raise ConfigurationError(f"无法读取 {path.name}，请恢复配置后重启。") from None
    if not isinstance(value, dict):
        raise ConfigurationError(f"{path.name} 格式无效。")
    return value


def write_override(path: Path, value: dict) -> None:
    # Same directory for atomic replacement. NamedTemporaryFile starts at 0600.
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(value, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def account_settings(settings: Settings) -> Settings:
    value = read_override(settings.data_dir / "account.json")
    if value is None:
        return settings
    try:
        username, encoded = value["username"], value["password_hash"]
        if (not isinstance(username, str) or not username.strip() or len(username) > 100
                or extract_parameters(encoded).type != Type.ID):
            raise ValueError
    except (KeyError, ValueError, TypeError, AttributeError):
        raise ConfigurationError("account.json 无效，请恢复账号配置后重启。") from None
    return replace(settings, admin_username=username, password_hash=encoded)


def connection_settings(settings: Settings) -> Settings:
    for provider, keys in (("bangumi", ("bangumi_token", "bangumi_user_agent")), ("emby", ("emby_token", "emby_base_url"))):
        value = read_override(settings.data_dir / f"{provider}.json")
        if value is None:
            continue
        if provider == "bangumi":
            proxy = value.pop("bangumi_proxy_url", None)
            if proxy is not None and not isinstance(proxy, str):
                raise ConfigurationError("bangumi.json 代理配置无效。")
            stored_token = "bangumi_token" in value
            settings = replace(settings, bangumi_proxy_url=validate_proxy_url(proxy) if proxy else proxy,
                               bangumi_token_in_settings=stored_token)
            if not stored_token:
                keys = ()
        if set(value) != {"identity", *keys} or not all(isinstance(x, str) and x for x in value.values()):
            raise ConfigurationError(f"{provider}.json 无效，请恢复服务配置后重启。")
        identity_key = "bangumi_account_id" if provider == "bangumi" else "emby_server_id"
        settings = replace(settings, **{identity_key: value["identity"]}, **{key: value[key] for key in keys})
    return settings
