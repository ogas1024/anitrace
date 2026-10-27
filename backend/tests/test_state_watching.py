"""Item-state rounds and reversible, non-counting episode facts."""
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.db.models import CollectionSnapshot, WatchRecord, WatchRun
from app.services.bangumi import apply_snapshot
from app.services.lifecycle import recover_startup
from app.services.portability import export_database, import_document
from test_watching_actions import watching, action, chapters, operation, complete_through
from test_history import history, write, wt


def state(client, work_id, status, *, key=None, revision=None):
    current = client.get(f'/api/v1/works/{work_id}').json()['collection']
    return write(client, 'PUT', f'/works/{work_id}/collection', {
        'status': status, 'expected_revision': current['revision'] if revision is None else revision}, key)


def viewing(client, work_id):
    return client.get(f'/api/v1/works/{work_id}/watching').json()


def count(client, work_id):
    return client.get(f'/api/v1/works/{work_id}/viewings').json()['total']


def fact(client, work_id, run, episode_id=102, watch_time=None):
    result = write(client, 'POST', f'/works/{work_id}/watch-records', {
        'kind': 'episode_completed', 'episode_id': episode_id, 'run_id': run['id'],
        'watch_time': watch_time or wt(), 'sync_episode': False})
    assert result.status_code == 201, result.text
    return result.json()['record']


def undo(client, work_id, run, episode_id=102, *, key=None, records=None):
    if records is None:
        records = next(ep for ep in chapters(client, work_id).json()['items'] if ep['episode_id'] == episode_id)['completed_records']
    return write(client, 'POST', f'/works/{work_id}/episode-undo', {
        'run_id': run['id'], 'episode_id': episode_id, 'records': records}, key)


def test_five_states_own_rounds_and_unfinished_changes_never_add_one(watching):
    app, client, work_id, up = watching
    assert state(client, work_id, 'watching').status_code == 200
    run = viewing(client, work_id)['current_run']
    assert count(client, work_id) == 1
    for target in ('on_hold', 'dropped', 'wish', 'watching'):
        assert state(client, work_id, target).status_code == 200
        with app.state.database.sessions.begin() as session:
            apply_snapshot(session.get(CollectionSnapshot, work_id), target)
        current = viewing(client, work_id)['current_run']
        assert current['id'] == run['id'] and current['result'] is None
        assert current['state'] == ('active' if target == 'watching' else 'paused')
        assert count(client, work_id) == 1
    assert state(client, work_id, 'completed').status_code == 200
    assert viewing(client, work_id)['runs'][0]['result'] == 'completed'
    assert count(client, work_id) == 1
    assert state(client, work_id, 'watching').status_code == 200
    assert viewing(client, work_id)['current_run']['id'] != run['id']
    assert count(client, work_id) == 2
    assert [row['type'] for row in up.episodes] == [2, 0, 1]
    assert all(set(__import__('json').loads(row.content)) == {'type'} for row in up.writes)


def test_same_state_key_replay_and_backfill_have_no_duplicate_round_or_completion(watching, tmp_path):
    app, client, work_id, up = watching
    revision = client.get(f'/api/v1/works/{work_id}').json()['collection']['revision']
    key = str(uuid4())
    first = state(client, work_id, 'watching', key=key, revision=revision)
    total = len(up.writes)
    assert state(client, work_id, 'watching', key=key, revision=revision).json() == first.json()
    assert state(client, work_id, 'watching').status_code == 200
    assert len(up.writes) == total and count(client, work_id) == 1
    run = viewing(client, work_id)['current_run']
    backfill = write(client, 'POST', f'/works/{work_id}/watch-records', {
        'kind': 'work_completed', 'run_id': run['id'], 'watch_time': run['start_time'], 'sync_episode': False})
    assert backfill.status_code == 201 and viewing(client, work_id)['current_run'] is None
    assert state(client, work_id, 'completed').status_code == 200
    assert state(client, work_id, 'completed').status_code == 200
    assert count(client, work_id) == 1
    with app.state.database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(WatchRecord).where(WatchRecord.kind == 'work_completed')) == 1
    document = export_database(app.state.database.path)
    imported = tmp_path / 'state-import.sqlite3'
    import_document(document, imported)
    assert export_database(imported)['history'] == document['history']
    # A later website state has a different revision and cannot reuse that old completion.
    up.status = 3
    with app.state.database.sessions.begin() as session:
        apply_snapshot(session.get(CollectionSnapshot, work_id), 'watching')
    assert state(client, work_id, 'completed').status_code == 200
    assert count(client, work_id) == 2


@pytest.mark.parametrize('target', ['watching', 'completed'])
def test_rejected_state_never_publishes_a_false_round_or_completion(watching, target):
    app, client, work_id, up = watching
    if target == 'completed':
        assert state(client, work_id, 'watching').status_code == 200
    before = count(client, work_id)
    up.failure = 'reject'
    result = state(client, work_id, target)
    assert result.status_code == 503
    assert count(client, work_id) == before
    assert operation(client, result)['state'] == 'failed'
    with app.state.database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(WatchRecord).where(WatchRecord.kind == 'work_completed')) == 0


@pytest.mark.parametrize('target', ['watching', 'completed'])
def test_uncertain_state_restart_and_readonly_recovery_publish_once(watching, tmp_path, target):
    app, client, work_id, up = watching
    if target == 'completed':
        state(client, work_id, 'watching')
    before = count(client, work_id)
    up.failure = 'lost'
    result = state(client, work_id, target)
    assert result.status_code == 202
    assert count(client, work_id) == before
    writes = len(up.writes)
    import_document(export_database(app.state.database.path), tmp_path / 'uncertain-state.sqlite3')
    recover_startup(app.state.database, app.state.settings)
    up.failure, up.unreadable = None, False
    app.state.collections.confirm_pending(automatic=False)
    assert operation(client, result)['state'] == 'succeeded'
    assert count(client, work_id) == (before + 1 if target == 'watching' else before)
    app.state.collections.confirm_pending(automatic=False)
    assert len(up.writes) == writes
    with app.state.database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(WatchRecord).where(WatchRecord.kind == ('started' if target == 'watching' else 'work_completed'))) == 1


def test_old_unfinished_abandon_can_resume_without_another_round_and_keeps_old_fact(watching, tmp_path):
    app, client, work_id, _ = watching
    run = action(client, work_id, 'rewatch').json()['run']
    abandoned = action(client, work_id, 'abandon', run=run).json()['record']
    assert state(client, work_id, 'watching').status_code == 200
    assert viewing(client, work_id)['current_run']['id'] == run['id'] and count(client, work_id) == 1
    with app.state.database.sessions() as session:
        assert session.get(WatchRecord, abandoned['id']).retracted
    import_document(export_database(app.state.database.path), tmp_path / 'legacy-resume.sqlite3')


def test_episode_records_and_undo_never_change_item_round_or_number(watching, tmp_path):
    app, client, work_id, up = watching
    state(client, work_id, 'watching')
    first = viewing(client, work_id)['current_run']
    old = fact(client, work_id, first)
    state(client, work_id, 'completed'); state(client, work_id, 'watching')
    current = viewing(client, work_id)['current_run']
    a = fact(client, work_id, current, watch_time=wt('year', '2000'))
    b = fact(client, work_id, current)
    before = client.get(f'/api/v1/works/{work_id}/viewings').json()
    assert before['items'][0]['run']['id'] == current['id']
    key = str(uuid4())
    records = [{'id': a['id'], 'revision': 1}, {'id': b['id'], 'revision': 1}]
    result = undo(client, work_id, current, key=key, records=records)
    assert result.status_code == 200 and result.json()['local_result'] == 'saved'
    assert undo(client, work_id, current, key=key, records=records).json() == result.json()
    assert client.get(f'/api/v1/works/{work_id}/viewings').json() == before
    assert up.status == 3 and viewing(client, work_id)['current_run']['id'] == current['id']
    with app.state.database.sessions() as session:
        assert not session.get(WatchRecord, old['id']).retracted
        assert all(session.get(WatchRecord, row['id']).retracted for row in (a, b))
    import_document(export_database(app.state.database.path), tmp_path / 'undo-import.sqlite3')


def test_episode_undo_conflict_is_atomic_and_keeps_newer_facts(watching):
    app, client, work_id, _ = watching
    state(client, work_id, 'watching')
    run = viewing(client, work_id)['current_run']
    old = fact(client, work_id, run)
    fact(client, work_id, run)
    result = undo(client, work_id, run, records=[{'id': old['id'], 'revision': 1}])
    assert result.status_code == 409
    with app.state.database.sessions() as session:
        assert not any(session.scalars(select(WatchRecord.retracted).where(WatchRecord.episode_id == 102)))


def test_cumulative_episode_undo_preserves_anchor_identity_and_remains_offline(watching):
    app, client, work_id, up = watching
    state(client, work_id, 'watching')
    run = viewing(client, work_id)['current_run']
    assert complete_through(client, work_id, 102, run=run, sync=False).status_code == 201
    anchor = viewing(client, work_id)['resume_point']
    rows = next(ep for ep in chapters(client, work_id).json()['items'] if ep['episode_id'] == 102)['completed_records']
    writes = len(up.writes)
    app.state.collections.provider = None
    assert undo(client, work_id, run, records=rows).status_code == 200
    after = viewing(client, work_id)['resume_point']
    assert after['id'] == anchor['id'] and after['position_seconds'] == 0
    assert after['revision'] == anchor['revision'] + 1 and len(up.writes) == writes
    assert count(client, work_id) == 1
