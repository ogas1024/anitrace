"""Read the release title from one public Mikan episode page."""
import re
from html.parser import HTMLParser
from urllib.parse import urlsplit

import httpx

from app.api.errors import ApiError
from app.providers.resource_http import fetch_html

ALLOWED_HOSTS = {"mikanani.me", "mikanime.tv"}
EPISODE_PATH = re.compile(r"/Home/Episode/([a-f0-9]{40})", re.IGNORECASE | re.ASCII)
TITLE_SUFFIX = " - Mikan Project"


def episode_url(value: str) -> str:
    try:
        parts = urlsplit(value)
        match = EPISODE_PATH.fullmatch(parts.path)
        valid = (
            parts.scheme in {"http", "https"} and parts.hostname in ALLOWED_HOSTS
            and parts.port in {None, 443} and parts.username is None and parts.password is None
            and not parts.query and not parts.fragment
            and not any(char.isspace() or ord(char) < 32 for char in value)
        )
    except ValueError:
        valid, match = False, None
    if not valid or match is None:
        raise ApiError(422, "VALIDATION_ERROR", "自动读取仅支持蜜柑的公开单集资源页；也可以直接粘贴标题。")
    return "https://mikanani.me/Home/Episode/" + match[1].lower()


class EpisodeTitleParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.in_title = False
        self.has_episode_heading = False
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self.in_title = True
        if tag == "p" and "episode-title" in (dict(attrs).get("class") or "").split():
            self.has_episode_heading = True

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.in_title:
            self.parts.append(data)


def extract_title(html: str) -> str:
    parser = EpisodeTitleParser()
    parser.feed(html)
    # The on-page heading appends the file size. The document title has the original release text.
    title = "".join(parser.parts).strip()
    release_title = title.removesuffix(TITLE_SUFFIX).strip()
    if not parser.has_episode_heading or not title.endswith(TITLE_SUFFIX) or not 1 <= len(release_title) <= 1000:
        raise ApiError(502, "SOURCE_UNAVAILABLE", "未找到帖子标题，请手动粘贴；已有资源不会改变。")
    return release_title


async def fetch_title(
    url: str, *, proxy_url: str | None = None, transport: httpx.AsyncBaseTransport | None = None,
) -> str:
    return extract_title(await fetch_html(episode_url(url), proxy_url=proxy_url, transport=transport))
