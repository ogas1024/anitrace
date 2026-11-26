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
    """Identify a cour from consistent dated media within its contiguous numbering.

    A larger TMDB season may contain one Bangumi cour: persist only that range.
    A single actual episode can establish presence without a complete season.
    """
    regular = sorted((c for c in chapters if c['episode_type'] == 0), key=lambda c: c['sort'])
    if not regular or (len(regular) == 1 and not allow_single):
        return None
    first = regular[0]['sort']
    if first < 1 or first != int(first) or [c['sort'] for c in regular] != list(range(int(first), int(first) + len(regular))):
        return None
    # An actual episode anchors the offset between Bangumi cour numbering and
    # the Emby season. Check every available anchor for agreement. Missing
    # files do not disqualify a cour; contradictory numbered files do.
    rows = [ep for ep in episodes if ep.actual is True and ep.ParentIndexNumber == season
            and ep.IndexNumber is not None and ep.IndexNumber > 0]
    if len(regular) == 1 and (len(episodes) != 1 or len(rows) != 1):
        return None
    offsets = set()
    for ep in rows:
        positions = [i for i, chapter in enumerate(regular) if same_day(chapter.get('air_date'), ep.PremiereDate)]
        if len(positions) > 1:
            return None
        if positions:
            offsets.add(ep.IndexNumber - positions[0])
    if len(offsets) != 1:
        return None
    start = offsets.pop()
    end = start + len(regular) - 1
    if start < 1:
        return None
    seen = set()
    for ep in rows:
        if not start <= ep.IndexNumber <= end:
            continue
        if ep.IndexNumber in seen or ep.IndexNumberEnd not in {None, ep.IndexNumber}:
            return None
        seen.add(ep.IndexNumber)
        expected = regular[ep.IndexNumber - start].get('air_date')
        if day(expected) and day(ep.PremiereDate) and not same_day(expected, ep.PremiereDate):
            return None
    return start, end
