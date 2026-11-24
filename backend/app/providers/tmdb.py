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
