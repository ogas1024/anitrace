"""Value-only acceptance cases; never import an application or read secrets."""
import json
from pathlib import Path
import re

BINDING_FIELDS = ('kind','tmdb_id','season_number','episode_start','episode_end')


def load_case(path: Path) -> dict:
    if path.stat().st_size > 65536:
        raise ValueError('Case too large')
    def unique(pairs):
        result = {}
        for key,value in pairs:
            if key in result:
                raise ValueError('Duplicate field')
            result[key] = value
        return result
    case = json.loads(path.read_text(),object_pairs_hook=unique)
    if not isinstance(case,dict) or set(case) != {'case_id','subjects'}:
        raise ValueError('Invalid case fields')
    if not isinstance(case['case_id'],str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',case['case_id']):
        raise ValueError('Invalid case id')
    rows = case['subjects']
    if not isinstance(rows,list) or not 1 <= len(rows) <= 25:
        raise ValueError('Use 1-25 explicit subjects')
    seen = set()
    for row in rows:
        if not isinstance(row,dict) or not {'subject_id','expect'} <= row.keys() or row.keys()-{'subject_id','expect','bindings'}:
            raise ValueError('Invalid subject fields')
        sid = row['subject_id']
        if type(sid) is not int or sid < 1 or sid in seen:
            raise ValueError('Invalid or duplicate subject id')
        seen.add(sid)
        if row['expect'] not in {'match','preserve'}:
            raise ValueError('Invalid expectation')
        if row['expect'] == 'match' and not row.get('bindings'):
            raise ValueError('Match requires independently checked bindings')
        if 'bindings' not in row:
            continue
        if not isinstance(row['bindings'],list) or len(row['bindings']) > 20:
            raise ValueError('Invalid bindings')
        for binding in row['bindings']:
            if not isinstance(binding,dict) or set(binding) != set(BINDING_FIELDS):
                raise ValueError('Declare exact binding identity and range')
            if binding['kind'] not in {'season','movie'} or not isinstance(binding['tmdb_id'],str) or not re.fullmatch(r'[1-9][0-9]*',binding['tmdb_id']):
                raise ValueError('Invalid media identity')
            season,start,end = (binding[k] for k in BINDING_FIELDS[2:])
            if binding['kind'] == 'movie':
                valid = (season,start,end) == (None,None,None)
            else:
                valid = all(type(n) is int for n in (season,start,end)) and season > 0 and 0 < start <= end
            if not valid:
                raise ValueError('Invalid exact range')
    return case


def compact(bindings):
    return sorted((tuple(binding[k] for k in BINDING_FIELDS) for binding in bindings),key=repr)


def check_result(expectation, before, after):
    preserved = before == after
    exact = 'bindings' not in expectation or compact(after) == compact(expectation['bindings'])
    return exact and (expectation['expect'] == 'match' or preserved)
