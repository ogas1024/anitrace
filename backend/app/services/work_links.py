"""External navigation only. Never guess a media match or embed provider credentials."""
import re
from urllib.parse import parse_qsl, urlsplit

from app.providers.tmdb import BASE, public_mapping, target_label
from app.api.schemas import ExternalLink, Media, MediaBinding, ResourceInput, WorkLinks


def safe_browser_url(value: str) -> str | None:
    try:
        url = ResourceInput.validate_source_url(value)
        parts = urlsplit(url)
        # Some web clients put their query inside the hash router.
        queries = [parts.query, parts.fragment.partition('?')[2]]
        forbidden = {'api_key', 'apikey', 'token', 'access_token', 'x-emby-token', 'x-mediabrowser-token', 'authorization', 'accesstoken', 'password', 'passwd'}
        if any(key.casefold() in forbidden for query in queries for key, _ in parse_qsl(query)):
            return None
        return url
    except (ValueError, TypeError):
        return None


def build_work_links(subject_id: int, bindings: list[MediaBinding], media: Media,
                     emby_item_urls: dict[str, str] | None = None, *, tmdb_override: str | None = None, search_target: str | None = None, mapping_target: str | None = None) -> WorkLinks:
    result = WorkLinks(bangumi=f"https://bgm.tv/subject/{subject_id}")
    for binding in bindings:
        if binding.tmdb_id and re.fullmatch(r"[1-9][0-9]*", binding.tmdb_id):
            if binding.kind == "movie":
                url, label = f"https://www.themoviedb.org/movie/{binding.tmdb_id}", "TMDB · 电影"
            elif binding.season_number is not None and binding.season_number >= 0:
                url = f"https://www.themoviedb.org/tv/{binding.tmdb_id}/season/{binding.season_number}"
                label = f"TMDB · 第 {binding.season_number} 季"
            else:
                continue
            link = ExternalLink(label=label, url=url)
            if link not in result.tmdb:
                result.tmdb.append(link)
        # P3 supplies links verified against the configured Emby web client.
        # This is not an API base URL or a guessed router template.
        if media.state == "present" and not media.stale and binding.emby_item_id:
            url = safe_browser_url((emby_item_urls or {}).get(str(binding.id), ""))
            if url:
                link = ExternalLink(label=f"Emby · {'电影' if binding.kind == 'movie' else '第 ' + str(binding.season_number) + ' 季'}", url=url)
                if link not in result.emby:
                    result.emby.append(link)
    result.tmdb_source = 'emby' if result.tmdb else None
    if tmdb_override:
        target = tmdb_override.removeprefix(BASE)
        result.tmdb = [ExternalLink(label=target_label(target), url=tmdb_override)]
        result.tmdb_source = 'manual'
    elif not result.tmdb and (target := mapping_target or public_mapping().get(subject_id)):
        result.tmdb = [ExternalLink(label=target_label(target), url=BASE + target)]
        result.tmdb_source = 'wikidata'
    elif not result.tmdb and search_target:
        result.tmdb = [ExternalLink(label=target_label(search_target), url=BASE + search_target)]
        result.tmdb_source = 'tmdb'
    return result


def emby_browser_url(web_url: str, server_id: str, item_id: str) -> str:
    """Only use an explicitly verified object-link template, never the API base."""
    from urllib.parse import quote
    if '{item_id}' not in web_url or '{server_id}' not in web_url:
        return ''
    value = web_url.replace('{item_id}', quote(item_id, safe='')).replace('{server_id}', quote(server_id, safe=''))
    return safe_browser_url(value) or ''
