"""Deterministic proposals: names narrow the search; dates prove episode ranges.

No episode watch mappings or histories are inferred here. Ambiguity is explicit.
"""
from datetime import date
import re
import unicodedata


def normalized_name(value):
    return ''.join(unicodedata.normalize('NFKC', value).casefold().split())


def search_names(work):
    names = list(dict.fromkeys(n.strip()[:200] for n in (work.name_cn, work.name) if n.strip()))
    # Only remove an explicit season/cour suffix, retaining the original query.
    for name in list(names):
        base = re.sub(r'\s*(?:第[一二三四五六七八九十0-9]+[季期]|(?:season|part)\s*\d+)\s*$', '', name, flags=re.I).strip()
        if base and base != name and base not in names:
            names.append(base)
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


def episode_range(chapters, episodes, season):
    """Require all regular chapters, distinct dates, contiguous exact numbering.

    A larger TMDB season may contain one Bangumi cour: persist only that range.
    Missing episodes, merged files, SP, repeated/unknown dates stay manual.
    """
    regular = sorted((c for c in chapters if c['episode_type'] == 0), key=lambda c: c['sort'])
    if len(regular) < 2 or [c['sort'] for c in regular] != list(range(1, len(regular) + 1)):
        return None
    if len({day(c.get('air_date')) for c in regular}) != len(regular) or any(day(c.get('air_date')) is None for c in regular):
        return None
    # Missing numbering, virtual placeholders and merged files cannot establish a complete match.
    rows = [ep for ep in episodes if ep.actual is True and ep.ParentIndexNumber == season and ep.IndexNumber is not None
        and ep.IndexNumber > 0 and ep.IndexNumberEnd in {None, ep.IndexNumber}]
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
