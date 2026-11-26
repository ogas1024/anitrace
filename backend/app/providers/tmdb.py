"""Public navigation identities, independent of media ownership and presence."""
from functools import cache
from pathlib import Path
import re
from urllib.parse import urlsplit

BASE = 'https://www.themoviedb.org/'
ENTRY = re.compile(r'(movie|tv)/([1-9][0-9]*)(?:-[^/]+)?(?:/season/(0|[1-9][0-9]*))?/?')


@cache
def public_mapping() -> dict[int, str]:
    lines = Path(__file__).with_name('tmdb_mapping.tsv').read_text().splitlines()
    return {int(subject): target for subject, target in (line.split('\t') for line in lines)}


def canonical_target(url: str) -> str:
    if any(char.isspace() or ord(char) < 32 or ord(char) == 127 or char == '\\' for char in url):
        raise ValueError('Invalid TMDB URL')
    parts = urlsplit(url)
    match = ENTRY.fullmatch(parts.path.removeprefix('/'))
    if (parts.scheme != 'https' or parts.netloc.lower() not in {'www.themoviedb.org', 'themoviedb.org'}
            or not match):
        raise ValueError('Expected a TMDB movie, TV or season URL')
    kind, identity, season = match.groups()
    if season is None:
        return f'{kind}/{identity}'
    if kind != 'tv':
        raise ValueError('Only TV entries have seasons')
    return f'tv/{identity}/season/{season}'


def target_label(target: str) -> str:
    parts = target.split('/')
    if len(parts) == 4:
        return f'TMDB · 第 {parts[3]} 季'
    return 'TMDB · 电影' if parts[0] == 'movie' else 'TMDB · 剧集'


def work_target(work):
    if work.tmdb_override:
        return canonical_target(work.tmdb_override)
    return work.tmdb_mapping_target or public_mapping().get(work.bangumi_subject_id) or work.tmdb_search_target


def search(client, work):
    """Return exact title candidates and a unique full-date match, when present."""
    from app.services.media_matching import normalized_name
    names = list(dict.fromkeys(n for n in (work.name, work.name_cn) if n))
    titles = {normalized_name(n) for n in names}
    candidates = {}
    complete = True
    for name in names:
        response = client.get('/3/search/multi', params={'query': name, 'language': 'zh-CN'})
        response.raise_for_status()
        page = response.json()
        if page['page'] != 1 or not isinstance(page['results'], list):
            raise ValueError('invalid search results')
        complete &= page['total_pages'] <= 1
        for row in page['results']:
            kind = row.get('media_type')
            if kind not in {'movie', 'tv'}:
                continue
            key = 'title' if kind == 'movie' else 'name'
            if not any(normalized_name(n) in titles for n in (row.get(key), row.get('original_' + key)) if n):
                continue
            if type(row['id']) is not int or row['id'] < 1:
                raise ValueError('invalid search identity')
            target = f"{kind}/{row['id']}"
            candidates[target] = dict(target=target, title=row[key],
                date=row.get('release_date' if kind == 'movie' else 'first_air_date') or None)
    matches = [key for key, item in candidates.items() if work.air_date and item['date'] == work.air_date]
    selected = matches[0] if complete and len(matches) == 1 else None
    return selected, list(candidates.values())
