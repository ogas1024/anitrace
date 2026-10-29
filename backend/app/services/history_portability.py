"""History serialization and relational validation shared by offline portability."""
import json

from app.api.history_schemas import PortableHistory, bounds
from app.db.models import (HistoryImport, HistoryImportIdentity, HistoryImportRequest,
    HistoryMutation, Operation, ResumePoint, WatchBaseline, WatchEpisode, WatchIntent, WatchRecord, WatchRun,
    EmbyWatchMapping, EmbyWatchEvidence, EmbyWatchRequest)

TABLES = {'episodes': WatchEpisode, 'baselines': WatchBaseline, 'runs': WatchRun,
          'records': WatchRecord, 'resume_points': ResumePoint, 'mutations': HistoryMutation, 'intents': WatchIntent}
IMPORT_TABLES = {'imports': HistoryImport, 'import_identities': HistoryImportIdentity, 'import_requests': HistoryImportRequest}
EMBY_TABLES = {'emby_mappings': EmbyWatchMapping, 'emby_evidence': EmbyWatchEvidence, 'emby_requests': EmbyWatchRequest}


def empty_history():
    return {key: [] for key in TABLES | IMPORT_TABLES | EMBY_TABLES}


def validate_history(value, work_ids):
    value = PortableHistory.model_validate(value).model_dump(mode='json')
    for intent in value['intents']:
        if intent['kind'] == 'episode_write' and intent['payload'].get('completion_watch_time') is None:
            # Do not add default metadata to old immutable request payloads.
            intent['payload'].pop('completion_watch_time', None)
    maps = {}
    all_ids = set()
    current, baseline_works, anchors, terminals, starts = set(), set(), set(), {}, set()
    for key in TABLES:
        rows = value[key]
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
        if row['retracted'] or row['run_id'] is None or row['source'].get('work_completion_confirmed') is False:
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
        operation_id = row['result_body']['remote_operation_id']
        if operation_id is not None:
            intent = maps['intents'].get(operation_id)
            if intent is None or intent['work_id'] != row['work_id'] or intent['request_key'] != row['request_key']:
                raise ValueError('Invalid remote intention association')
    keys = set()
    for intent in value['intents']:
        if intent['request_key'] in keys:
            raise ValueError('Duplicate intent request key')
        keys.add(intent['request_key'])
        from app.services.history import digest_input
        mutation = maps['mutations'].get(intent['request_key'])
        if mutation:
            record = mutation['result_body']['record']
            anchor = mutation['result_body']['resume_point']
            if (intent['kind'] != 'episode_write' or mutation['result_body']['remote_operation_id'] != intent['id']
                    or mutation['payload_hash'] != intent['payload_hash']):
                raise ValueError('Request key collision')
            if record is not None and anchor is None and record['id'] == intent['record_id']:
                original_payload = {key: record[key] for key in ('kind', 'watch_time', 'run_id', 'episode_id')}
                original_payload.update(sync_episode=True,
                    expected_episode_revision=intent['payload']['expected_episode_revision'])
                digest = digest_input('record', intent['work_id'], original_payload)
            elif anchor is not None and record is None and intent['record_id'] is None:
                if (anchor['run_id'] != intent['run_id'] or anchor['position_seconds'] is not None
                        or anchor['episode_id'] not in intent['payload']['episode_ids']
                        or intent['payload']['status'] != 'completed'):
                    raise ValueError('Invalid cumulative completion intent')
                original_payload = {key: anchor[key] for key in ('run_id', 'episode_id', 'position_seconds')}
                original_payload.update(complete_through=True, sync_episode=True,
                    expected_revision=anchor['revision'] - 1,
                    expected_episode_revision=intent['payload']['expected_episode_revision'])
                if intent['payload'].get('completion_watch_time') is not None:
                    original_payload['watch_time'] = intent['payload']['completion_watch_time']
                digest = digest_input('resume', intent['work_id'], original_payload)
            else:
                raise ValueError('Missing local basis for chapter intent')
        else:
            if intent['kind'] == 'watch_action' and intent['payload']['action'] == 'set_state':
                from app.services.bangumi import collection_digest
                digest = collection_digest(intent['work_id'], intent['payload']['status'], intent['payload']['expected_collection_revision'])
            else:
                digest = digest_input(intent['kind'], intent['work_id'], intent['payload'])
        if digest != intent['payload_hash']:
            raise ValueError('Intention payload digest mismatch')
        for field, table in (('run_id', 'runs'), ('record_id', 'records')):
            identity = intent[field]
            if identity is not None and (identity not in maps[table] or maps[table][identity]['work_id'] != intent['work_id']):
                raise ValueError('Invalid intent reference')
        if intent['kind'] == 'watch_action':
            from app.api.history_schemas import ActionInput, StateInput
            if intent['payload']['action'] == 'set_state':
                StateInput.model_validate(intent['payload'])
            else:
                ActionInput.model_validate(intent['payload'])
            if intent['payload'].get('run_id') is not None and intent['run_id'] != intent['payload']['run_id']:
                raise ValueError('Intention run mismatch')
        else:
            from app.api.history_schemas import EpisodeIntentInput
            EpisodeIntentInput.model_validate(intent['payload'])
            for episode_id in intent['payload']['episode_ids']:
                if episode_id not in maps['episodes'] or maps['episodes'][episode_id]['work_id'] != intent['work_id']:
                    raise ValueError('Invalid intent chapter')
            result_ids = [row['episode_id'] for row in intent['episode_results']]
            if sorted(result_ids) != sorted(intent['payload']['episode_ids']):
                raise ValueError('Incomplete chapter results')
        if (intent['result_body'] is None) != (intent['result_http_status'] is None):
            raise ValueError('Incomplete intent result')
        if intent['result_body'] is not None:
            from app.api.history_schemas import ActionResult
            from app.api.errors import ErrorResponse
            body = intent['result_body']
            if intent['result_http_status'] >= 400:
                # Stored failures do not contain a request-specific request_id.
                ErrorResponse.model_validate({'error': dict(body['error'], request_id='portable')})
                if body['error']['operation_id'] != intent['id']:
                    raise ValueError('Invalid error intention')
            else:
                if intent['kind'] == 'watch_action' and intent['payload']['action'] == 'set_state':
                    from app.api.history_schemas import StateResult
                    parsed = StateResult.model_validate(body)
                    if parsed.operation_id != intent['id'] or str(parsed.work.id) != intent['work_id']:
                        raise ValueError('Invalid item-state result identity')
                    continue
                parsed = ActionResult.model_validate(body)
                if parsed.intent_id != intent['id'] or parsed.operation_id != intent['id']:
                    raise ValueError('Invalid intent result identity')
                for field, table in (('run', 'runs'), ('record', 'records')):
                    snapshot = body[field]
                    if snapshot is not None:
                        target = maps[table].get(snapshot['id'])
                        if (target is None or target['work_id'] != intent['work_id']
                                or snapshot['revision'] > target['revision']
                                or intent[field + '_id'] != snapshot['id']):
                            raise ValueError('Invalid intention result reference')
    imports, identities, associations, request_keys = {}, set(), set(), set(maps['mutations']) | keys
    for row in value['imports']:
        result = row['result_body']
        if (row['id'] in all_ids or row['id'] in imports or result['import_id'] != row['id']
                or result['local_result'] != 'saved' or result['created'] + result['kept'] + result['covered'] > 10000):
            raise ValueError('Invalid import identity or result')
        imports[row['id']] = row
    for row in value['import_identities']:
        identity = row['account_id'], row['work_id']
        if identity in identities or row['work_id'] not in work_ids or row['import_id'] not in imports:
            raise ValueError('Invalid import suppression identity')
        identities.add(identity)
        associations.add((row['import_id'], row['work_id']))
    for row in value['import_requests']:
        job = imports.get(row['import_id'])
        result = row['result_body']
        if (row['request_key'] in request_keys or job is None or result['import_id'] != row['import_id']
                or dict(result, local_result='saved') != job['result_body']):
            raise ValueError('Invalid import receipt')
        request_keys.add(row['request_key'])
    # Pre-H04 v2 files may contain a standalone imported baseline source; keep them readable.
    for row in value['baselines']:
        import_id = row['source']['import_id']
        if import_id in imports and (import_id, row['work_id']) not in associations:
            raise ValueError('Missing baseline import suppression')
    validate_emby_history(value, maps, work_ids, all_ids)
    return value


def export_history(connection):
    result = empty_history()
    json_fields = {'watch_time', 'start_time', 'end_time', 'source', 'result_body', 'payload', 'episode_results', 'episode_ids', 'record_ids'}
    for key, model in (TABLES | IMPORT_TABLES | EMBY_TABLES).items():
        for raw in connection.execute(f'SELECT * FROM {model.__tablename__} ORDER BY 1'):
            row = dict(raw)
            for field in json_fields & row.keys() - ({'source'} if key in {'emby_evidence', 'resume_points'} else set()):
                row[field] = json.loads(row[field]) if row[field] is not None else None
            for field in ('time_lower', 'time_upper', 'date_lower', 'date_upper'):
                row.pop(field, None)
            if 'retracted' in row:
                row['retracted'] = bool(row['retracted'])
            if 'episode_side_effect' in row:
                row['episode_side_effect'] = bool(row['episode_side_effect'])
            for field in ('active', 'paused'):
                if field in row:
                    row[field] = bool(row[field])
            result[key].append(row)
    return PortableHistory.model_validate(result).model_dump(mode='json')


def import_history(session, value):
    for key, model in (TABLES | IMPORT_TABLES | EMBY_TABLES).items():
        for raw in value[key]:
            row = dict(raw)
            if key == 'baselines':
                row.pop('previously_watched')
            if key in {'baselines', 'records'}:
                values = bounds(row['watch_time'])
                row.update(zip(('time_lower', 'time_upper', 'date_lower', 'date_upper'), values))
            session.add(model(**row))
        # Explicit dependency order: identities, baselines, runs, records, anchors, mutations.
        session.flush()
    # Portable intentions are recoverable observations, never a queued outbound write.
    from app.services.watching import target_status
    for intent in value['intents']:
        status = intent['result_http_status']
        pending = status is None
        error = intent['result_body'].get('error') if status and status >= 400 else None
        payload = intent['payload']
        operation_kind = 'collection_write' if intent['kind'] == 'watch_action' and payload['action'] == 'set_state' else intent['kind']
        session.add(Operation(id=intent['id'], kind=operation_kind,
            state='uncertain' if pending else 'failed' if error else 'succeeded',
            request_key=intent['request_key'], work_id=intent['work_id'], payload_hash=intent['payload_hash'],
            target_status=target_status(payload) if intent['kind'] == 'watch_action' else None,
            expected_revision=payload.get('expected_collection_revision', payload.get('expected_episode_revision')),
            created_at=intent['created_at'], finished_at=None if pending else intent['created_at'],
            result_http_status=202 if pending else status, result_body=intent['result_body'],
            error_code='RESTORE_UNCERTAIN' if pending else error['code'] if error else None,
            error_message='恢复后仅可只读确认。' if pending else error['message'] if error else None))
        if intent['episode_side_effect'] or error and error['code'] == 'EPISODE_SIDE_EFFECT':
            from app.db.models import ProviderState
            session.get(ProviderState, 'bangumi').episode_writes_blocked = True


def validate_emby_history(value, maps, work_ids, all_ids):
    mappings, identities, dedupe, active = {}, set(), set(), set()
    for row in value['emby_mappings']:
        identity = row['server_id'], row['user_id'], row['item_id']
        if row['id'] in all_ids or row['id'] in mappings or (identity, row['work_id']) in identities or row['work_id'] not in work_ids or (row['active'] and identity in active):
            raise ValueError('Invalid Emby mapping identity')
        mappings[row['id']] = row
        identities.add((identity, row['work_id']))
        if row['active']:
            active.add(identity)
        for episode_id in row['episode_ids']:
            if episode_id not in maps['episodes'] or maps['episodes'][episode_id]['work_id'] != row['work_id']:
                raise ValueError('Invalid Emby mapping chapter')
        if len(set(row['episode_ids'])) != len(row['episode_ids']):
            raise ValueError('Duplicate Emby chapters')
    ids = set(mappings) | all_ids
    for row in value['emby_evidence']:
        if row['id'] in ids or row['dedupe_key'] in dedupe or (row['work_id'] is not None and row['work_id'] not in work_ids):
            raise ValueError('Invalid Emby evidence identity')
        ids.add(row['id']); dedupe.add(row['dedupe_key'])
        mapping = mappings.get(row['mapping_id'])
        if row['mapping_id'] is not None and (mapping is None or mapping['work_id'] != row['work_id']
                or row['mapping_revision'] is None or row['mapping_revision'] > mapping['revision']
                or (mapping['server_id'], mapping['user_id'], mapping['item_id']) != (row['server_id'], row['user_id'], row['item_id'])):
            raise ValueError('Invalid evidence mapping')
        for episode_id in row['episode_ids']:
            if episode_id not in maps['episodes'] or maps['episodes'][episode_id]['work_id'] != row['work_id']:
                raise ValueError('Invalid evidence chapter')
        if row['state'] == 'recorded' and not row['record_ids']:
            raise ValueError('Missing evidence records')
        if len(set(row['record_ids'])) != len(row['record_ids']):
            raise ValueError('Duplicate evidence records')
        for record_id in row['record_ids']:
            record = maps['records'].get(record_id)
            # Human corrections are preserved; current chapter may differ from the original evidence.
            if record is None or record['work_id'] != row['work_id']:
                raise ValueError('Invalid evidence record')
    request_keys = set(maps['mutations']) | {r['request_key'] for r in value['intents']} | {r['request_key'] for r in value['import_requests']}
    for row in value['emby_requests']:
        if row['request_key'] in request_keys or row['result_body']['created'] + row['result_body']['kept'] > 500:
            raise ValueError('Invalid Emby import receipt')
        request_keys.add(row['request_key'])
