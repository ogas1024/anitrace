"""History serialization and relational validation shared by offline portability."""
import json

from app.api.history_schemas import PortableHistory, bounds
from app.db.models import HistoryMutation, ResumePoint, WatchBaseline, WatchEpisode, WatchRecord, WatchRun

TABLES = {'episodes': WatchEpisode, 'baselines': WatchBaseline, 'runs': WatchRun,
          'records': WatchRecord, 'resume_points': ResumePoint, 'mutations': HistoryMutation}


def empty_history():
    return {key: [] for key in TABLES}


def validate_history(value, work_ids):
    value = PortableHistory.model_validate(value).model_dump(mode='json')
    maps = {}
    all_ids = set()
    current, baseline_works, anchors, terminals, starts = set(), set(), set(), {}, set()
    for key, rows in value.items():
        id_field = 'episode_id' if key == 'episodes' else 'request_key' if key == 'mutations' else 'id'
        maps[key] = {}
        for row in rows:
            identity = row[id_field]
            # UUIDs are global across history objects, simplifying stable references.
            if identity in maps[key] or key not in {'episodes', 'mutations'} and identity in all_ids:
                raise ValueError('Duplicate history identity')
            maps[key][identity] = row
            if key not in {'episodes', 'mutations'}:
                all_ids.add(identity)
            if row['work_id'] not in work_ids:
                raise ValueError('Unknown history work')
    for row in value['baselines']:
        if row['work_id'] in baseline_works:
            raise ValueError('Duplicate baseline work')
        baseline_works.add(row['work_id'])
    for run in value['runs']:
        if run['state'] in {'active', 'paused'}:
            if run['work_id'] in current:
                raise ValueError('Multiple current runs')
            current.add(run['work_id'])

    def references(row):
        for key, identity in (('runs', row.get('run_id')), ('episodes', row.get('episode_id'))):
            if identity is not None:
                target = maps[key].get(identity)
                if target is None or target['work_id'] != row['work_id'] or key == 'runs' and target['state'] == 'draft':
                    raise ValueError('Invalid cross-work history reference')

    for row in value['records']:
        references(row)
        if row['retracted'] or row['run_id'] is None:
            continue
        if row['kind'] == 'started':
            if row['run_id'] in starts or maps['runs'][row['run_id']]['start_time'] != row['watch_time']:
                raise ValueError('Inconsistent run start')
            starts.add(row['run_id'])
        if row['kind'] in {'work_completed', 'abandoned'}:
            if row['run_id'] in terminals:
                raise ValueError('Multiple terminal bases')
            terminals[row['run_id']] = row
    for run in value['runs']:
        terminal = terminals.get(run['id'])
        expected = {'completed': 'work_completed', 'abandoned': 'abandoned'}.get(run['result'])
        if expected and (terminal is None or terminal['kind'] != expected or terminal['watch_time'] != run['end_time']):
            raise ValueError('Missing run terminal basis')
        if terminal and expected != terminal['kind']:
            raise ValueError('Inconsistent run terminal basis')
    for row in value['resume_points']:
        references(row)
        scope = row['work_id'], row['run_id']
        if scope in anchors:
            raise ValueError('Duplicate resume scope')
        anchors.add(scope)
    for row in value['mutations']:
        for field, key in (('baseline', 'baselines'), ('run', 'runs'), ('record', 'records'), ('resume_point', 'resume_points')):
            snapshot = row['result_body'][field]
            if snapshot:
                target = maps[key].get(snapshot['id'])
                if target is None or snapshot['work_id'] != row['work_id'] or target['work_id'] != row['work_id']:
                    raise ValueError('Invalid mutation result association')
                if snapshot['revision'] > target['revision']:
                    raise ValueError('Mutation result from future revision')
                references(snapshot)
    return value


def export_history(connection):
    result = empty_history()
    json_fields = {'watch_time', 'start_time', 'end_time', 'source', 'result_body'}
    for key, model in TABLES.items():
        for raw in connection.execute(f'SELECT * FROM {model.__tablename__} ORDER BY 1'):
            row = dict(raw)
            for field in json_fields & row.keys():
                row[field] = json.loads(row[field])
            for field in ('time_lower', 'time_upper', 'date_lower', 'date_upper'):
                row.pop(field, None)
            if 'retracted' in row:
                row['retracted'] = bool(row['retracted'])
            result[key].append(row)
    return PortableHistory.model_validate(result).model_dump(mode='json')


def import_history(session, value):
    for key, model in TABLES.items():
        for raw in value[key]:
            row = dict(raw)
            if key == 'baselines':
                row.pop('previously_watched')
            elif key == 'resume_points':
                row.pop('source')
            if key in {'baselines', 'records'}:
                values = bounds(row['watch_time'])
                row.update(zip(('time_lower', 'time_upper', 'date_lower', 'date_upper'), values))
            session.add(model(**row))
        # Explicit dependency order: identities, baselines, runs, records, anchors, mutations.
        session.flush()
