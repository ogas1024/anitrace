"""Deterministic proposals: names narrow the search; dates prove episode ranges.

No episode watch mappings or histories are inferred here. Ambiguity is explicit.
"""
from datetime import date
import re
import unicodedata


def normalized_name(value):
    return ''.join(c for c in unicodedata.normalize('NFKC', value).casefold()
        if not c.isspace() and not unicodedata.category(c).startswith('P'))


# Strip only explicit season/cour descriptors, repeatedly from the end. Never
# equate an ordinal in a Bangumi title with an Emby season number.
SEASON_SUFFIX = re.compile(r'''\s*[（(]?\s*(?:
    第[一二三四五六七八九十百0-9]+[季期部]
    |(?:the\s+)?final\s+season
    |(?:season|part)\s*[.．]?\s*(?:[0-9]+|[IVX]+)
    |[0-9]+(?:st|nd|rd|th)\s+season
    |最[终終][季章]|完[结結][篇編]|[前后後上下][篇編]
    )\s*[）)]?\s*$''', re.I | re.X)


def search_names(work):
    names = list(dict.fromkeys(n.strip()[:200] for n in (work.name_cn, work.name) if n.strip()))
    # Keep original identities as well as every explicit family-name variant.
    for name in list(names):
        while True:
            base = SEASON_SUFFIX.sub('', name).strip()
            if not base or base == name:
                break
            if base not in names:
                names.append(base)
            name = base
    return names


def day(value):
    try:
        return date.fromisoformat(value[:10]) if value else None
    except (ValueError, TypeError):
        return None


def same_day(left, right):
    a, b = day(left), day(right)
    return a is not None and b is not None and abs((a - b).days) <= 1


def ranges_overlap(left_start, left_end, right_start, right_end):
    return left_start is None or right_start is None or max(left_start, right_start) <= min(left_end, right_end)


def episode_range(chapters, episodes, season, *, allow_single=False):
    """Require all regular chapters, distinct dates, contiguous exact numbering.

    A larger TMDB season may contain one Bangumi cour: persist only that range.
    Missing episodes, merged files, SP, repeated/unknown dates stay manual.
    """
    regular = sorted((c for c in chapters if c['episode_type'] == 0), key=lambda c: c['sort'])
    if not regular or (len(regular) == 1 and not allow_single):
        return None
    first = regular[0]['sort']
    if first < 1 or first != int(first) or [c['sort'] for c in regular] != list(range(int(first), int(first) + len(regular))):
        return None
    if len({day(c.get('air_date')) for c in regular}) != len(regular) or any(day(c.get('air_date')) is None for c in regular):
        return None
    # Missing numbering, virtual placeholders and merged files cannot establish a complete match.
    rows = [ep for ep in episodes if ep.actual is True and ep.ParentIndexNumber == season and ep.IndexNumber is not None
        and ep.IndexNumber > 0 and ep.IndexNumberEnd in {None, ep.IndexNumber}]
    # A one-episode TV special can only represent a complete, separately named
    # season with one physical episode; never extract one date from a long cour.
    if len(regular) == 1 and (len(episodes) != 1 or len(rows) != 1):
        return None
    chosen = []
    for chapter in regular:
        matches = [ep for ep in rows if same_day(chapter['air_date'], ep.PremiereDate)]
        if len(matches) != 1:
            return None
        chosen.append(matches[0])
    numbers = [ep.IndexNumber for ep in chosen]
    if len({ep.Id for ep in chosen}) != len(regular) or numbers != list(range(numbers[0], numbers[0] + len(regular))):
        return None
    # Ambiguous duplicate versions/numbering cannot be silently selected.
    if any(sum(ep.IndexNumber == n for ep in rows) != 1 for n in numbers):
        return None
    return numbers[0], numbers[-1]
