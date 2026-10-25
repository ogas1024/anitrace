"""Read only one explicitly supplied public topic. Never crawl, execute or download assets."""
import asyncio
import re
from html.parser import HTMLParser
from urllib.parse import urlsplit

import httpx

from app.api.errors import ApiError

MAX_BYTES = 1024 * 1024
ALLOWED_HOSTS = {"dmhy.org", "www.dmhy.org", "share.dmhy.org"}


def topic_url(value: str) -> str:
    try:
        parts = urlsplit(value)
        valid = (
            parts.scheme in {"http", "https"} and parts.hostname in ALLOWED_HOSTS
            and parts.port in {None, 443} and parts.username is None and parts.password is None
            and not parts.query and not parts.fragment
            and re.fullmatch(r"/topics/view/[1-9][0-9]*(?:_[A-Za-z0-9_.-]+)?\.html", parts.path)
            and not any(char.isspace() or ord(char) < 32 for char in value)
        )
    except ValueError:
        valid = False
    if not valid:
        raise ApiError(422, "VALIDATION_ERROR", "自动读取仅支持 dmhy 的公开帖子链接；也可以直接粘贴标题。")
    # The request authority is constant, never a caller-supplied host or port.
    return "https://dmhy.org" + parts.path


class TopicTitleParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.in_topic = False
        self.in_heading = False
        self.done = False
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "div" and "topic-title" in (dict(attrs).get("class") or "").split():
            self.in_topic = True
        if self.in_topic and tag == "h3" and not self.done:
            self.in_heading = True

    def handle_endtag(self, tag):
        if tag == "h3" and self.in_heading:
            self.in_heading = False
            self.done = True
        if tag == "div":
            self.in_topic = False

    def handle_data(self, data):
        if self.in_heading:
            self.parts.append(data)


def extract_title(html: str) -> str:
    parser = TopicTitleParser()
    parser.feed(html)
    title = "".join(parser.parts).strip()
    if not parser.done or not title or len(title) > 1000:
        raise ApiError(502, "SOURCE_UNAVAILABLE", "未找到帖子标题，请手动粘贴；已有资源不会改变。")
    return title


async def fetch_title(url: str, *, transport: httpx.AsyncBaseTransport | None = None) -> str:
    target = topic_url(url)
    try:
        async with asyncio.timeout(10):
            async with httpx.AsyncClient(
                transport=transport, follow_redirects=False, trust_env=False, timeout=8,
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
                    return extract_title(content.decode("utf-8", errors="replace"))
    except (httpx.HTTPError, TimeoutError) as error:
        raise ApiError(502, "SOURCE_UNAVAILABLE", "读取帖子失败，请手动粘贴标题后继续。") from error
