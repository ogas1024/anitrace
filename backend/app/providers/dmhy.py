"""Read only one explicitly supplied public topic. Never crawl, execute or download assets."""
import re
from html.parser import HTMLParser
from urllib.parse import urlsplit

import httpx

from app.api.errors import ApiError
from app.providers.resource_http import fetch_html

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


async def fetch_title(
    url: str, *, proxy_url: str | None = None, transport: httpx.AsyncBaseTransport | None = None,
) -> str:
    return extract_title(await fetch_html(topic_url(url), proxy_url=proxy_url, transport=transport))
