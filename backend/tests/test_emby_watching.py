"""H05 real application boundaries with synthetic Emby only."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import copy
import json
import httpx
import pytest
from sqlalchemy import select
from app.db.models import EmbyWatchEvidence, EmbyWatchMapping, EmbyWatchPreview, ResumePoint, WatchRecord, WatchRun
from app.providers.emby import Emby
from app.services.portability import export_database, import_document, validate_document, backup_database, restore_database
from test_emby import ServerFixture
from test_history import history, write, record, seed_run, wt


class WatchingServer(ServerFixture):
    def handle(self, request):
        if '/Users/' in request.url.path:
            self.requests.append(request)
            assert request.method == 'GET' and request.headers['X-Emby-Token'] == 'synthetic-emby'
            if self.failure: return httpx.Response(self.failure)
            key = request.url.path.split('/')[-1]
            return httpx.Response(200, json=self.rows[key] | {'UserData': {'Played': True,
                'PlayCount': 12, 'LastPlayedDate': '2026-10-25T00:00:00Z', 'PlaybackPositionTicks': 100}})
        return super().handle(request)


@pytest.fixture
def emby_history(history):
    app, client, work, other = history
    settings = replace(app.state.settings, emby_base_url='http://emby.invalid', emby_token='synthetic-emby',
        emby_watch_server_id='server-A', emby_watch_user_id='user-A', emby_webhook_secret='s' * 48)
    app.state.settings = app.state.media.settings = app.state.emby_watching.settings = settings
    upstream = WatchingServer()
    app.state.media.provider = Emby(settings.emby_base_url, settings.emby_token, transport=httpx.MockTransport(upstream.handle))
    response = client.put(f'/api/v1/works/{work}/bindings', json={'targets': [{'kind': 'season', 'emby_item_id': 's1', 'episode_start': None, 'episode_end': None}]})
    assert response.status_code == 200, response.text
    response = client.put(f'/api/v1/works/{work}/emby-watch-mappings', json={'item_id': 'ep1', 'episode_ids': [101], 'expected_revision': 0})
    assert response.status_code == 200, response.text
    response = client.put('/api/v1/emby/watching', json={'enabled': True, 'auto_record': True, 'sync_episodes': False, 'expected_revision': 0})
    assert response.status_code == 200, response.text
    return app, client, work, other, upstream


def payload(seconds=0, position=0, event='playback.progress', session='play-1'):
    stamp = (datetime(2026, 10, 1, tzinfo=timezone.utc) + timedelta(seconds=seconds)).isoformat().replace('+00:00', 'Z')
    return dict(Event=event, Server={'Id': 'server-A'}, User={'Id': 'user-A'}, Item={'Id': 'ep1', 'RunTimeTicks': 600 * 10_000_000},
        Date=stamp, PlaybackInfo={'PositionTicks': position * 10_000_000, 'PlaySessionId': session})


def send(client, value, secret='s' * 48):
    return client.post('/api/v1/integrations/emby/events', json=value, headers={'Authorization': '', 'X-AniTrace-Emby-Secret': secret})


def play(client, session='play-1', offset=0, seek=False):
    for second in range(0, 601, 60):
        result = send(client, payload(second + offset, second if not seek else (0 if second == 0 else 599),
            event='playback.start' if second == 0 else 'playback.stop' if second == 600 else 'playback.progress', session=session))
        assert result.status_code == 202, result.text
    return result.json()['evidence_id']


def evidence(app, key):
    with app.state.database.sessions() as s: return s.get(EmbyWatchEvidence, key)


def test_completion_replay_retraction_and_same_day_rewatch(emby_history):
    app, client, work, _, upstream = emby_history
    key = play(client); row = evidence(app, key)
    assert (row.state, row.reason) == ('recorded', 'coverage_v1')
    first = row.record_ids[0]
    assert send(client, payload(600, 600, 'playback.stop')).json()['duplicate']
    with app.state.database.sessions() as s:
        saved = s.get(WatchRecord, first)
        assert saved.episode_id == 101 and saved.watch_time['value'] == '2026-10-01T00:10:00Z'
        assert saved.source['kind'] == 'emby' and saved.run_id is None
    assert write(client, 'POST', f'/watch-records/{first}/retract', {'expected_revision': 1}).status_code == 200
    assert send(client, payload(600, 600, 'playback.stop')).json()['duplicate']
    second = play(client, session='play-2', offset=3600)
    assert evidence(app, second).state == 'recorded' and evidence(app, second).record_ids != [first]
    assert all(r.method == 'GET' for r in upstream.requests) and app.state.collections.provider is None


@pytest.mark.parametrize('mode', ['seek', 'test', 'missing_session', 'missing_time', 'played_only'])
def test_weak_evidence_does_not_complete(emby_history, mode):
    app, client, work, _, _ = emby_history
    if mode == 'seek': key = play(client, seek=True)
    else:
        value = payload(10, 2 if mode == 'test' else 600, 'playback.stop')
        if mode == 'missing_session': value['PlaybackInfo'].pop('PlaySessionId')
        if mode == 'missing_time': value.pop('Date')
        if mode == 'played_only': value['Item']['UserData'] = {'Played': True, 'PlayCount': 100}
        key = send(client, value).json()['evidence_id']
    assert evidence(app, key).state == 'pending'
    with app.state.database.sessions() as s: assert not list(s.scalars(select(WatchRecord).where(WatchRecord.work_id == work)))


def test_late_event_and_manual_progress_protection(emby_history):
    app, client, work, _, _ = emby_history
    old = seed_run(app, work, start=wt('exact', '2026-09-30T00:00:00Z', 'UTC'))
    with app.state.database.sessions.begin() as s:
        r = s.get(WatchRun, old); r.state, r.result, r.end_time = 'ended', 'unknown', wt('exact', '2026-10-02T00:00:00Z', 'UTC')
    current = seed_run(app, work, start=wt('exact', '2026-10-15T00:00:00Z', 'UTC'))
    key = play(client)
    with app.state.database.sessions() as s:
        assert s.get(WatchRecord, evidence(app, key).record_ids[0]).run_id == old
        anchor = s.scalar(select(ResumePoint).where(ResumePoint.run_id == old))
        assert anchor.source == 'emby' and anchor.position_seconds == 540
    response = write(client, 'PUT', f'/works/{work}/resume-point', {'run_id': old, 'episode_id': 102,
        'position_seconds': 50.0, 'expected_revision': anchor.revision})
    assert response.status_code == 200, response.text
    assert send(client, payload(900, 590, session='continued')).status_code == 202
    with app.state.database.sessions() as s:
        anchor = s.get(ResumePoint, anchor.id)
        assert anchor.source == 'manual' and anchor.episode_id == 102 and anchor.position_seconds == 50
        assert s.get(WatchRun, current).state == 'active'


def test_manual_first_explicit_link_keeps_date(emby_history):
    app, client, work, _, _ = emby_history
    saved = record(client, work, wt('year', '2018'), kind='episode_completed', episode_id=101).json()['record']
    row = evidence(app, play(client))
    assert (row.reason, row.state) == ('possible_duplicate', 'pending')
    response = client.post(f'/api/v1/emby/evidence/{row.id}/resolve', json={'expected_revision': row.revision, 'action': 'link', 'record_ids': [saved['id']]})
    assert response.status_code == 200, response.text
    with app.state.database.sessions() as s:
        assert len(list(s.scalars(select(WatchRecord)))) == 1 and s.get(WatchRecord, saved['id']).watch_time == wt('year', '2018')


def test_mapping_changes_future_only_and_cross_work_rejected(emby_history):
    app, client, work, _, _ = emby_history
    row = evidence(app, play(client))
    mapping = client.get(f'/api/v1/works/{work}/emby-watch-mappings').json()[0]
    body = dict(item_id='ep1', episode_ids=[104], expected_revision=mapping['revision'])
    assert client.put(f'/api/v1/works/{work}/emby-watch-mappings', json=body).status_code == 422
    body['episode_ids'] = [102, 103]
    response = client.put(f'/api/v1/works/{work}/emby-watch-mappings', json=body)
    assert response.status_code == 200, response.text
    with app.state.database.sessions() as s: assert s.get(WatchRecord, row.record_ids[0]).episode_id == 101
    assert len(evidence(app, play(client, session='merged', offset=3600)).record_ids) == 2


def test_import_is_unknown_time_pending_then_confirmed_and_permanent_dedupe(emby_history):
    app, client, work, _, upstream = emby_history
    preview = client.post('/api/v1/history/imports', json={'source': 'emby', 'mode': 'preview'})
    assert preview.status_code == 200, preview.text
    assert preview.json()['total'] == 1 and 'LastPlayedDate' not in preview.text
    body = {'source': 'emby', 'mode': 'apply', 'preview_id': preview.json()['preview_id']}
    result = write(client, 'POST', '/history/imports', body)
    assert result.status_code == 200 and result.json()['created'] == 1, result.text
    assert write(client, 'POST', '/history/imports', body).json()['local_result'] == 'unchanged'
    row = client.get('/api/v1/emby/evidence').json()['items'][0]
    assert row['source'] == 'import' and row['occurred_at'] is None
    response = client.post(f"/api/v1/emby/evidence/{row['id']}/resolve", json={'action': 'confirm', 'expected_revision': row['revision']})
    assert response.status_code == 200, response.text
    with app.state.database.sessions() as s: assert s.get(WatchRecord, response.json()['record_ids'][0]).watch_time == {'precision': 'unknown'}
    assert app.state.collections.provider is None
    next_preview = client.post('/api/v1/history/imports', json={'source': 'emby', 'mode': 'preview'}).json()
    assert write(client, 'POST', '/history/imports', body | {'preview_id': next_preview['preview_id']}).json()['created'] == 0


@pytest.mark.parametrize('fault', ['expired', 'mapping', 'server', 'unavailable'])
def test_import_failure_never_publishes_partial(emby_history, fault):
    app, client, work, _, upstream = emby_history
    preview = client.post('/api/v1/history/imports', json={'source': 'emby', 'mode': 'preview'}).json()
    if fault == 'expired':
        with app.state.database.sessions.begin() as s: s.get(EmbyWatchPreview, preview['preview_id']).expires_at = '2000-01-01T00:00:00Z'
    elif fault == 'mapping':
        with app.state.database.sessions.begin() as s: s.scalar(select(EmbyWatchMapping)).revision += 1
    else:
        if fault == 'server': upstream.server_id = 'server-B'
        else: upstream.failure = 503
        response = client.post('/api/v1/history/imports', json={'source': 'emby', 'mode': 'preview'})
        assert response.status_code in {409, 502}; return
    response = write(client, 'POST', '/history/imports', {'source': 'emby', 'mode': 'apply', 'preview_id': preview['preview_id']})
    assert response.status_code == 409 and client.get('/api/v1/emby/evidence').json()['total'] == 0


@pytest.mark.parametrize('fault', ['secret', 'agent', 'query', 'server', 'user', 'size', 'json', 'url'])
def test_inbound_auth_scope_size_and_sanitization(emby_history, fault):
    app, client, _, _, upstream = emby_history
    value = payload(event='playback.stop'); before = len(upstream.requests)
    headers = {'Authorization': '', 'X-AniTrace-Emby-Secret': 's' * 48}
    if fault == 'secret': response = send(client, value, secret='wrong')
    elif fault == 'agent': response = client.post('/api/v1/integrations/emby/events', json=value)
    elif fault == 'query': response = client.post('/api/v1/integrations/emby/events?token=ignored', json=value, headers=headers)
    elif fault in {'server', 'user'}:
        value['Server' if fault == 'server' else 'User']['Id'] = 'other'; response = send(client, value)
    elif fault == 'size': value['Path'] = 'x' * 70000; response = send(client, value)
    elif fault == 'json': response = client.post('/api/v1/integrations/emby/events', content='bad', headers=headers | {'Content-Type': 'application/json'})
    else:
        value['Path'] = 'http://credentials.invalid/private'; value['Item']['Path'] = value['Path']; response = send(client, value)
    if fault == 'url':
        assert response.status_code == 202
        assert 'credentials' not in json.dumps(evidence(app, response.json()['evidence_id']).__dict__, default=str)
    else:
        assert response.status_code in {401, 403, 413, 422}, response.text
        assert len(upstream.requests) == before


@pytest.mark.parametrize('kind', ['json', 'sqlite'])
def test_portability_keeps_evidence_mapping_and_correction(emby_history, tmp_path, kind):
    app, client, _, _, _ = emby_history
    row = evidence(app, play(client)); record_id = row.record_ids[0]
    assert write(client, 'PATCH', f'/watch-records/{record_id}', {'expected_revision': 1, 'watch_time': wt('year', '2018'), 'episode_id': 102}).status_code == 200
    before = export_database(app.state.database.path); validate_document(copy.deepcopy(before))
    target = tmp_path / f'restored-{kind}.sqlite3'
    if kind == 'json': import_document(before, target)
    else:
        backup = tmp_path / 'backup.sqlite3'; backup_database(app.state.database.path, backup); restore_database(backup, target)
    after = export_database(target)
    for key in ('emby_evidence', 'emby_mappings', 'records'): assert before['history'][key] == after['history'][key]


def test_failure_isolation_and_disabled_collector(emby_history):
    app, client, work, _, upstream = emby_history
    upstream.failure = 503
    row = evidence(app, send(client, payload(600, 600, 'playback.stop')).json()['evidence_id'])
    assert row.reason == 'source_unavailable' and record(client, work).status_code == 201
    state = client.get('/api/v1/emby/watching').json()
    assert client.put('/api/v1/emby/watching', json={'enabled': False, 'auto_record': False, 'sync_episodes': False, 'expected_revision': state['revision']}).status_code == 200
    assert send(client, payload(601, 600, 'playback.stop')).status_code == 409 and record(client, work).status_code == 201


def test_two_real_completions_are_not_day_deduplicated(emby_history):
    app, client, _, _, _ = emby_history
    one, two = play(client), play(client, session='another-device', offset=3600)
    assert evidence(app, one).state == evidence(app, two).state == 'recorded'
    assert evidence(app, one).record_ids != evidence(app, two).record_ids


def test_late_progress_reconciles_stop_without_duplicate_history(emby_history):
    app, client, _, _, _ = emby_history
    row = evidence(app, send(client, payload(600, 600, 'playback.stop')).json()['evidence_id'])
    assert row.state == 'pending'
    for seconds in range(0, 600, 60):
        assert send(client, payload(seconds, seconds, 'playback.start' if seconds == 0 else 'playback.progress')).status_code == 202
    assert evidence(app, row.id).state == 'recorded'
    assert send(client, payload(600, 600, 'playback.stop')).json()['duplicate']


@pytest.mark.parametrize('mode', ['op', 'pause_overnight'])
def test_bounded_op_skip_and_overnight_pause_are_coverage(emby_history, mode):
    app, client, _, _, _ = emby_history
    assert send(client, payload(0, 0, 'playback.start')).status_code == 202
    if mode == 'op':
        assert send(client, payload(1, 120)).status_code == 202
        for second in range(180, 601, 60):
            result = send(client, payload(second - 119, second, 'playback.stop' if second == 600 else 'playback.progress'))
    else:
        for second in range(60, 301, 60): send(client, payload(second, second, 'playback.pause' if second == 300 else 'playback.progress'))
        send(client, payload(86400, 300, 'playback.unpause'))
        for second in range(360, 601, 60):
            result = send(client, payload(86400 + second - 300, second, 'playback.stop' if second == 600 else 'playback.progress'))
    assert evidence(app, result.json()['evidence_id']).state == 'recorded'


def configure_bangumi(app, work):
    from app.db.models import Work, CollectionSnapshot, ProviderState
    from app.providers.bangumi import Bangumi
    from app.services.resources import utc_now
    from test_watching_actions import Upstream
    with app.state.database.sessions.begin() as s:
        upstream = Upstream(s.get(Work, work).bangumi_subject_id)
        upstream.status = 3; upstream.episodes[0]['type'] = 0
        snap = s.get(CollectionSnapshot, work); snap.present, snap.status = True, 'watching'
        state = s.get(ProviderState, 'bangumi')
        state.identity, state.last_success_at, state.config_fingerprint = '7', utc_now(), app.state.collections.fingerprint
    app.state.collections.settings = replace(app.state.collections.settings, bangumi_token='synthetic', bangumi_user_agent='fixture/AniTrace/0.1')
    app.state.collections.provider = Bangumi('synthetic', 'fixture/AniTrace/0.1', transport=httpx.MockTransport(upstream), sleep=lambda _: None)
    return upstream


@pytest.mark.parametrize('mode', ['success', 'reject', 'lost', 'side_effect'])
def test_auto_chapter_sync_results_are_separate_and_never_replayed(emby_history, mode):
    from app.db.models import EmbyWatchPreference
    app, client, work, _, _ = emby_history
    upstream = configure_bangumi(app, work)
    if mode in {'reject', 'lost'}: upstream.failure = mode
    if mode == 'side_effect': upstream.side_effect = True
    with app.state.database.sessions.begin() as s: s.get(EmbyWatchPreference, 1).sync_episodes = True
    row = evidence(app, play(client))
    assert row.state == 'recorded' and len(row.record_ids) == 1
    assert len(upstream.writes) == 1
    assert all('episodes' in r.url.path for r in upstream.writes)
    assert (row.remote_error is None) == (mode == 'success')
    before = len(upstream.writes)
    app.state.emby_watching.recover()
    send(client, payload(600, 600, 'playback.stop'))
    assert len(upstream.writes) == before


def test_movie_records_dont_finish_run_and_explicit_finish_reuses_observation(emby_history):
    from app.db.models import WatchRecord
    from app.services.portability import export_database, validate_document
    app, client, work, _, _ = emby_history
    configure_bangumi(app, work)
    run = seed_run(app, work, start=wt('exact', '2026-09-30T00:00:00Z', 'UTC'))
    assert client.put(f'/api/v1/works/{work}/bindings', json={'targets': [{'kind': 'movie', 'emby_item_id': 'movie'}]}).status_code == 200
    assert client.put(f'/api/v1/works/{work}/emby-watch-mappings', json={'item_id': 'movie', 'episode_ids': [], 'expected_revision': 0}).status_code == 200
    for second in range(0, 601, 60):
        value = payload(second, second, 'playback.start' if second == 0 else 'playback.stop' if second == 600 else 'playback.progress')
        value['Item']['Id'] = 'movie'; response = send(client, value)
        assert response.status_code == 202, response.text
    row = evidence(app, response.json()['evidence_id'])
    assert row.state == 'recorded'
    with app.state.database.sessions() as s:
        assert s.get(WatchRun, run).state == 'active'
        assert s.get(WatchRecord, row.record_ids[0]).source['work_completion_confirmed'] is False
    validate_document(export_database(app.state.database.path))
    snap = client.get(f'/api/v1/works/{work}').json()['collection']
    response = write(client, 'PUT', f'/works/{work}/collection', {'status': 'completed', 'expected_revision': snap['revision']})
    assert response.status_code == 200, response.text
    with app.state.database.sessions() as s:
        assert s.get(WatchRun, run).state == 'ended'
        assert len(list(s.scalars(select(WatchRecord).where(WatchRecord.kind == 'work_completed')))) == 1
    validate_document(export_database(app.state.database.path))


def test_import_receipt_recovery_and_cross_endpoint_key_conflicts(emby_history, tmp_path):
    from uuid import uuid4
    app, client, work, _, _ = emby_history
    preview = client.post('/api/v1/history/imports', json={'source': 'emby', 'mode': 'preview'}).json()
    body = {'source': 'emby', 'mode': 'apply', 'preview_id': preview['preview_id']}
    key = str(uuid4())
    saved = write(client, 'POST', '/history/imports', body, key)
    assert saved.status_code == 200, saved.text
    assert write(client, 'POST', '/history/imports', body, key).json() == saved.json()
    assert write(client, 'POST', f'/works/{work}/watch-records', {'kind': 'work_completed', 'watch_time': {'precision': 'unknown'}}, key).status_code == 409
    second = client.post('/api/v1/history/imports', json={'source': 'emby', 'mode': 'preview'}).json()
    assert write(client, 'POST', '/history/imports', body | {'preview_id': second['preview_id']}, key).status_code == 409
    target = tmp_path / 'receipt.sqlite3'
    import_document(export_database(app.state.database.path), target)
    from app.db.session import Database
    from app.services.emby_watching import EmbyWatching
    restored = EmbyWatching(Database(target), app.state.settings, app.state.media, app.state.collections)
    assert restored.apply_preview(preview['preview_id'], key) == saved.json()
    assert restored.status()['enabled'] is False


def test_identity_change_disables_collection_and_rejects_old_evidence(emby_history):
    app, client, _, _, _ = emby_history
    row = evidence(app, send(client, payload(10, 10, 'playback.stop')).json()['evidence_id'])
    service = app.state.emby_watching
    service.settings = replace(service.settings, emby_watch_user_id='user-B')
    assert service.status()['enabled'] is False
    response = client.post(f'/api/v1/emby/evidence/{row.id}/resolve', json={'action': 'confirm', 'expected_revision': row.revision})
    assert response.status_code == 409


def test_concurrent_notifications_and_restart_review_are_durable(emby_history):
    from concurrent.futures import ThreadPoolExecutor
    from app.api.emby_watch_schemas import EventInput
    app, client, _, _, _ = emby_history
    service = app.state.emby_watching
    value = EventInput.model_validate(payload(600, 600, 'playback.stop'))
    with ThreadPoolExecutor(max_workers=2) as executor: results = list(executor.map(lambda _: service.receive(value), range(2)))
    assert results[0][0] == results[1][0] and sum(fresh for _, fresh in results) == 1
    service.recover()
    row = evidence(app, results[0][0])
    assert row.state == 'pending' and row.reason == 'restart_review'
    assert send(client, value.model_dump(mode='json')).json()['duplicate']


def test_storage_failure_is_not_acknowledged_and_new_business_routes_require_auth(emby_history, monkeypatch):
    from sqlalchemy.exc import SQLAlchemyError
    app, client, work, _, _ = emby_history
    assert client.get('/api/v1/emby/watching', headers={'Authorization': ''}).status_code == 401
    assert client.put(f'/api/v1/works/{work}/emby-watch-mappings', json={}, headers={'Authorization': ''}).status_code == 401
    def failure(_value): raise SQLAlchemyError('synthetic storage unavailable')
    monkeypatch.setattr(app.state.emby_watching, 'receive', failure)
    assert send(client, payload(600, 600, 'playback.stop')).status_code == 503
