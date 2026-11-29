"""Bounded, credential-isolated HTTP reads shared by resource providers."""
import asyncio

import httpx

from app.api.errors import ApiError

MAX_BYTES = 1024 * 1024


async def fetch_html(
    target: str, *, proxy_url: str | None = None, transport: httpx.AsyncBaseTransport | None = None,
) -> str:
    """Read a validated HTTPS target supplied by a registered resource reader."""
    try:
        async with asyncio.timeout(10):
            async with httpx.AsyncClient(
                proxy=proxy_url, transport=transport, follow_redirects=False, trust_env=False, timeout=8,
                headers={"User-Agent": "AniTrace/0.1 (personal resource title reader)",
                         "Accept": "text/html", "Accept-Encoding": "identity"},
            ) as client:
                async with client.stream("GET", target) as response:
                    if response.status_code != 200 or response.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "text/html":
                        raise ApiError(502, "SOURCE_UNAVAILABLE", "帖子暂时无法读取，请手动粘贴标题。")
                    # Reject compressed responses so the byte cap also limits decoding work.
                    if response.headers.get("content-encoding", "identity").lower() != "identity":
                        raise ApiError(502, "SOURCE_UNAVAILABLE", "帖子响应无法读取，请手动粘贴标题。")
                    content = bytearray()
                    async for chunk in response.aiter_bytes():
                        content.extend(chunk)
                        if len(content) > MAX_BYTES:
                            raise ApiError(502, "SOURCE_UNAVAILABLE", "帖子内容过大，请手动粘贴标题。")
                    return content.decode("utf-8", errors="replace")
    except (httpx.HTTPError, TimeoutError) as error:
        raise ApiError(502, "SOURCE_UNAVAILABLE", "读取帖子失败，请手动粘贴标题后继续。") from error
