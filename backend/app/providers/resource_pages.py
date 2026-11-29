"""Dispatch supported public pages; unknown sites never trigger a network request."""
from urllib.parse import urlsplit

from app.api.errors import ApiError
from app.providers import dmhy, mikan

# Small explicit table, not a plugin system. Each reader validates its own paths
# and requests a fixed HTTPS origin. Adding a site does not change the title parser.
TITLE_READERS = {
    **dict.fromkeys(dmhy.ALLOWED_HOSTS, dmhy.fetch_title),
    **dict.fromkeys(mikan.ALLOWED_HOSTS, mikan.fetch_title),
}


async def fetch_title(url: str, *, proxy_url: str | None = None) -> str:
    try:
        host = urlsplit(url).hostname
    except ValueError:
        host = None
    reader = TITLE_READERS.get(host)
    if reader is None:
        raise ApiError(422, "SOURCE_UNSUPPORTED", "这个站点暂不支持自动读取；请粘贴资源标题，仍可解析标签并保存来源。")
    return await reader(url, proxy_url=proxy_url)
