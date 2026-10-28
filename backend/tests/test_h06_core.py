"""W17: the complete manual path survives a configured, bound but failed auxiliary."""
import pytest

from app.services.portability import export_database, import_document
from test_history import history, record, write, wt
from test_watching_actions import watching, complete_through
from test_state_watching import state, viewing, count
from test_emby_watching import emby_history, payload, send


@pytest.mark.parametrize('disabled', [False, True], ids=['emby-unavailable', 'collector-disabled'])
def test_full_manual_flow_isolated_from_emby_failure(watching, emby_history, tmp_path, disabled):
    app, client, work, bangumi = watching
    auxiliary_app, _, _, _, emby = emby_history
    assert auxiliary_app is app
    emby.failure = 503
    # Exercise the actual auxiliary boundary before the core flow, not a mocked core method.
    failed = send(client, payload(600, 600, 'playback.stop'))
    assert failed.status_code == 202
    evidence = client.get('/api/v1/emby/evidence').json()['items']
    assert evidence[0]['reason'] == 'source_unavailable'
    if disabled:
        preferences = client.get('/api/v1/emby/watching').json()
        response = client.put('/api/v1/emby/watching', json={
            'enabled': False, 'auto_record': False, 'sync_episodes': False,
            'expected_revision': preferences['revision']})
        assert response.status_code == 200
    reads = len(emby.requests)
    assert state(client, work, 'watching').status_code == 200
    run = viewing(client, work)['current_run']
    revision = client.get(f'/api/v1/works/{work}/episodes').json()['episode_revision']
    assert record(client, work, wt(), kind='episode_completed', episode_id=101,
                  run_id=run['id'], sync_episode=True, expected_episode_revision=revision).status_code == 201
    assert complete_through(client, work, 102, run=run).status_code == 201
    assert state(client, work, 'on_hold').status_code == 200
    assert state(client, work, 'watching').status_code == 200
    assert viewing(client, work)['current_run']['id'] == run['id']
    assert state(client, work, 'completed').status_code == 200 and count(client, work) == 1
    assert state(client, work, 'watching').status_code == 200
    active = viewing(client, work)['current_run']['id']
    assert active != run['id']
    saved = record(client, work)
    assert saved.status_code == 201
    item = saved.json()['record']
    assert write(client, 'PATCH', f"/watch-records/{item['id']}", {
        'expected_revision': item['revision'], 'watch_time': wt('year', '2018')}).status_code == 200
    assert count(client, work) == 3
    timeline = client.get('/api/v1/timeline', params={'from_date': '2018-01-01', 'to_date': '2018-12-31'}).json()
    assert any(row['id'] == item['id'] and row['watch_time']['value'] == '2018' for row in timeline['items'])
    exported = export_database(app.state.database.path)
    target = tmp_path / 'h06-imported.sqlite3'
    import_document(exported, target)
    assert export_database(target)['history'] == exported['history']
    assert viewing(client, work)['current_run']['id'] == active
    assert len(emby.requests) == reads, 'Core commands must never query the failed Emby provider'
    assert bangumi.status == 3 and bangumi.writes
