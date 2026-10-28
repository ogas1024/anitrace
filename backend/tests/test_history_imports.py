"""H04 acceptance with local synthetic snapshots and forbidden provider access."""
from concurrent.futures import ThreadPoolExecutor
import copy
from uuid import uuid4

from alembic import command
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import event, func, select

from app.config import Settings
from app.db.models import (CollectionSnapshot, HistoryImport, HistoryImportIdentity, HistoryImportPreview,
    HistoryImportRequest, ProviderState, WatchBaseline, Work)
from app.db.session import Database, migration_config
from app.main import create_app
from app.services.history_imports import apply
from app.services.portability import (backup_database, export_database, import_document, restore_database,
    validate_document, PortabilityError)
from app.services.resources import utc_now
from test_history import history, record, write, wt

ROOT = '/api/v1/history/imports'


def synchronized(app):
    with app.state.database.sessions.begin() as session:
        state = session.get(ProviderState, 'bangumi')
        state.identity, state.last_success_at = '42', utc_now()
        state.config_fingerprint = app.state.collections.fingerprint
        state.error_code = None


@pytest.fixture
def imports(history, monkeypatch):
    app, client, work, other = history
    synchronized(app)
    with app.state.database.sessions.begin() as session:
        for key in (work, other):
            row = session.get(CollectionSnapshot, key)
            row.present, row.status, row.revision = True, 'completed', row.revision + 1
    def forbidden(*args, **kwargs):
        raise AssertionError('Import must never contact any provider')
    monkeypatch.setattr(app.state.collections, 'require_provider', forbidden)
    return app, client, work, other


def start(client):
    response = client.post(ROOT, json={'source': 'bangumi_baseline', 'mode': 'preview'})
    assert response.status_code == 200, response.text
    return response.json()


def commit(client, page, key=None):
    return client.post(ROOT, json={'source': 'bangumi_baseline', 'mode': 'apply', 'preview_id': page['preview_id']},
        headers={'Idempotency-Key': key or str(uuid4())})


def test_preview_apply_unknown_dates_and_no_viewing_count(imports):
    app, client, work, other = imports
    page = start(client)
    assert page['total'] == 2 and page['counts'] == {'create_baseline': 2, 'keep_existing': 0, 'covered_by_history': 0}
    assert all(row['action'] == 'create_baseline' for row in page['items'])
    assert client.get('/api/v1/timeline?time=unknown').json()['total'] == 0
    result = commit(client, page)
    assert result.status_code == 200 and result.json()['created'] == 2
    timeline = client.get('/api/v1/timeline?time=unknown').json()
    assert timeline['total'] == 2
    for item in timeline['items']:
        assert item['item_type'] == 'baseline' and item['watch_time'] == {'precision': 'unknown'}
        assert item['source'] == {'kind': 'bangumi_baseline', 'import_id': page['preview_id']}
    assert client.get('/api/v1/timeline').json()['total'] == 0
    assert client.get(f'/api/v1/works/{work}/viewings').json()['total'] == 0
    baseline = client.get(f'/api/v1/works/{work}/watching').json()['baseline']
    edited = write(client, 'PUT', f'/works/{work}/watch-baseline', {
        'previously_watched': True, 'watch_time': wt('year', '2018'), 'expected_revision': baseline['revision']})
    assert edited.status_code == 200 and edited.json()['baseline']['source'] == baseline['source']
    assert client.get(f'/api/v1/works/{work}/viewings').json()['total'] == 0
    second = start(client)
    assert second['counts']['keep_existing'] == 2 and commit(client, second).json()['created'] == 0
    assert client.get('/api/v1/timeline').json()['items'][0]['watch_time']['value'] == '2018'


@pytest.mark.parametrize('retracted', [False, True])
def test_manual_history_and_retraction_are_not_replaced(imports, retracted):
    app, client, work, other = imports
    saved = record(client, work).json()['record']
    if retracted:
        assert write(client, 'POST', f"/watch-records/{saved['id']}/retract", {'expected_revision': 1}).status_code == 200
    page = start(client)
    assert page['counts']['covered_by_history'] == 1
    assert commit(client, page).json() == dict(import_id=page['preview_id'], local_result='saved', created=1, kept=0, covered=1)
    assert client.get(f'/api/v1/works/{work}/watching').json()['baseline'] is None
    again = start(client)
    assert again['counts']['keep_existing'] == 2
    assert commit(client, again).json()['created'] == 0
    assert client.get(f'/api/v1/works/{work}/watching').json()['baseline'] is None


def test_keep_manual_date_and_skip_non_completed(imports):
    app, client, work, other = imports
    write(client, 'PUT', f'/works/{work}/watch-baseline', {
        'previously_watched': True, 'watch_time': wt('month', '2018-07'), 'expected_revision': 0})
    with app.state.database.sessions.begin() as session:
        session.get(CollectionSnapshot, other).status = 'watching'
    page = start(client)
    assert page['total'] == 1 and page['counts']['keep_existing'] == 1
    commit(client, page)
    baseline = client.get(f'/api/v1/works/{work}/watching').json()['baseline']
    assert baseline['watch_time'] == wt('month', '2018-07') and baseline['source']['kind'] == 'manual'


@pytest.mark.parametrize('change', ['collection', 'history', 'identity', 'resync'])
def test_snapshot_changes_reject_entire_preview(imports, change):
    app, client, work, other = imports
    page = start(client)
    if change == 'history':
        record(client, other)
    else:
        with app.state.database.sessions.begin() as session:
            if change == 'collection':
                session.get(CollectionSnapshot, work).revision += 1
            elif change == 'identity':
                session.get(ProviderState, 'bangumi').identity = '99'
            else:
                session.get(ProviderState, 'bangumi').last_success_at = '2020-01-01T00:00:00Z'
    for response in (client.get(ROOT + '/' + page['preview_id']), commit(client, page)):
        assert response.status_code == 409 and response.json()['error']['code'] == 'PREVIEW_STALE'
    with app.state.database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(WatchBaseline)) == 0
        assert session.scalar(select(func.count()).select_from(HistoryImport)) == 0


@pytest.mark.parametrize('field,value', [('last_success_at', None), ('config_fingerprint', 'changed'), ('error_code', 'IDENTITY_CHANGED')])
def test_sync_required_and_no_fallback(imports, field, value):
    app, client, work, _ = imports
    with app.state.database.sessions.begin() as session:
        setattr(session.get(ProviderState, 'bangumi'), field, value)
    response = client.post(ROOT, json={'source': 'bangumi_baseline', 'mode': 'preview'})
    assert response.status_code == 409 and response.json()['error']['code'] == 'SYNC_REQUIRED'


def test_expiry_replays_and_cross_endpoint_keys(imports):
    app, client, work, _ = imports
    old = start(client)
    with app.state.database.sessions.begin() as session:
        session.get(HistoryImportPreview, old['preview_id']).expires_at = '2000-01-01T00:00:00Z'
    for response in (client.get(ROOT + '/' + old['preview_id']), commit(client, old)):
        assert response.status_code == 409 and response.json()['error']['code'] == 'PREVIEW_EXPIRED'
    page, key = start(client), str(uuid4())
    result = commit(client, page, key).json()
    with app.state.database.sessions.begin() as session:
        session.get(HistoryImportPreview, page['preview_id']).expires_at = '2000-01-01T00:00:00Z'
        session.get(ProviderState, 'bangumi').last_success_at = None
    assert commit(client, page, key).json() == result
    assert commit(client, page).json() == dict(result, local_result='unchanged')
    assert commit(client, old, key).status_code == 409
    assert write(client, 'POST', f'/works/{work}/watch-records', {'kind': 'work_completed', 'watch_time': {'precision': 'unknown'}}, key).status_code == 409
    response = write(client, 'PUT', f'/works/{work}/collection', {'status': 'watching', 'expected_revision': 1}, key)
    assert response.status_code == 409 and response.json()['error']['code'] == 'IDEMPOTENCY_CONFLICT'
    local_key = str(uuid4())
    assert write(client, 'POST', f'/works/{work}/watch-records', {'kind': 'work_completed', 'watch_time': {'precision': 'unknown'}}, local_key).status_code == 201
    assert commit(client, page, local_key).status_code == 409


def test_pagination_is_frozen_local_and_counts_every_candidate(imports):
    app, client, work, _ = imports
    with app.state.database.sessions.begin() as session:
        for number in range(30):
            key = str(uuid4())
            session.add(Work(id=key, bangumi_subject_id=10000 + number, name=f'Work {number}', name_cn='',
                summary='', created_at=utc_now(), metadata_checked_at=utc_now()))
            session.flush()
            session.add(CollectionSnapshot(work_id=key, present=True, status='completed', revision=1, missing_runs=0))
    page = start(client)
    assert page['total'] == 32 and len(page['items']) == 24 and page['counts']['create_baseline'] == 32
    second = client.get(ROOT + '/' + page['preview_id'], params={'offset': 24, 'limit': 24}).json()
    assert second['counts'] == page['counts'] and len(second['items']) == 8
    assert len({row['work']['id'] for row in page['items'] + second['items']}) == 32
    assert client.get(ROOT + '/' + page['preview_id'], params={'limit': 101}).status_code == 422
    assert commit(client, page).json()['created'] == 32


def test_candidate_limit_rejects_without_truncating(imports, monkeypatch):
    from app.services import history_imports
    monkeypatch.setattr(history_imports, 'MAX_CANDIDATES', 1)
    app, client, _, _ = imports
    response = client.post(ROOT, json={'source': 'bangumi_baseline', 'mode': 'preview'})
    assert response.status_code == 422 and response.json()['error']['code'] == 'HISTORY_LIMIT_EXCEEDED'
    with app.state.database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(HistoryImportPreview)) == 0


def test_concurrent_and_failed_apply_are_atomic(imports):
    app, client, _, _ = imports
    page = start(client)
    attempts = []
    def fail(mapper, connection, target):
        attempts.append(target.id)
        if len(attempts) == 2:
            raise RuntimeError('synthetic storage failure')
    event.listen(WatchBaseline, 'before_insert', fail)
    try:
        with pytest.raises(RuntimeError):
            apply(app.state.database, app.state.collections, page['preview_id'], str(uuid4()))
    finally:
        event.remove(WatchBaseline, 'before_insert', fail)
    with app.state.database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(WatchBaseline)) == 0
        assert session.scalar(select(func.count()).select_from(HistoryImportIdentity)) == 0
        assert session.scalar(select(func.count()).select_from(HistoryImport)) == 0
    key = str(uuid4())
    with ThreadPoolExecutor(max_workers=3) as executor:
        results = list(executor.map(lambda _: apply(app.state.database, app.state.collections, page['preview_id'], key), range(3)))
    assert all(result == results[0] for result in results) and results[0]['created'] == 2
    with app.state.database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(WatchBaseline)) == 2
        assert session.scalar(select(func.count()).select_from(HistoryImportRequest)) == 1


def test_auth_csrf_strict_input_and_openapi(imports):
    app, client, _, _ = imports
    assert client.post(ROOT, json={'source': 'bangumi_baseline', 'mode': 'preview'}, headers={'Authorization': ''}).status_code == 401
    login = client.post('/api/v1/auth/login', json={'username': 'admin', 'password': 'synthetic history password'},
        headers={'Authorization': '', 'Origin': 'https://test.example'})
    csrf = login.json()['csrf_token']
    assert client.post(ROOT, json={'source': 'bangumi_baseline', 'mode': 'preview'}, headers={'Authorization': ''}).status_code == 403
    assert client.post(ROOT, json={'source': 'bangumi_baseline', 'mode': 'preview'},
        headers={'Authorization': '', 'Origin': 'https://test.example', 'X-CSRF-Token': csrf}).status_code == 200
    client.cookies.clear()
    assert client.post(ROOT, json={'source': 'emby', 'mode': 'preview'}).status_code == 503
    for payload in ( {'source': 'bangumi_baseline', 'mode': 'preview', 'items': []},
                    {'source': 'bangumi_baseline', 'mode': 'apply', 'preview_id': True}):
        assert client.post(ROOT, json=payload).status_code == 422
    page = start(client)
    assert client.post(ROOT, json={'source': 'bangumi_baseline', 'mode': 'apply', 'preview_id': page['preview_id']}).status_code == 422
    assert ROOT in app.openapi()['paths']


@pytest.mark.parametrize('recovery', ['json', 'sqlite'])
def test_restore_keeps_dedupe_dates_receipts_and_invalidates_previews(imports, tmp_path, recovery):
    app, client, work, other = imports
    saved = record(client, work).json()['record']
    page, key = start(client), str(uuid4())
    result = commit(client, page, key).json()
    write(client, 'POST', f"/watch-records/{saved['id']}/retract", {'expected_revision': 1})
    write(client, 'PUT', f'/works/{other}/watch-baseline', {'previously_watched': True,
        'expected_revision': 1, 'watch_time': wt('month', '2010-08')})
    unused = start(client)
    document = export_database(app.state.database.path)
    target = tmp_path / 'recovered.sqlite3'
    if recovery == 'json':
        import_document(copy.deepcopy(document), target)
    else:
        backup = tmp_path / 'backup.sqlite3'
        backup_database(app.state.database.path, backup)
        restore_database(backup, target)
    assert export_database(target)['history'] == document['history']
    settings = Settings(data_dir=tmp_path, public_origin='https://test.example', admin_username='admin', password_hash='fixture', agent_token='a'*48, auto_sync=False)
    restored = create_app(settings=settings, database_path=target)
    with TestClient(restored, base_url=settings.public_origin, headers={'Authorization': 'Bearer '+'a'*48}) as other_client:
        assert commit(other_client, page, key).json() == result
        assert commit(other_client, page).json() == dict(result, local_result='unchanged')
        assert other_client.post(ROOT, json={'source': 'bangumi_baseline', 'mode': 'preview'}).status_code == 409
        assert other_client.get(ROOT + '/' + unused['preview_id']).status_code == 404
        synchronized(restored)
        again = start(other_client)
        assert again['counts']['keep_existing'] == 2 and commit(other_client, again).json()['created'] == 0
        assert other_client.get(f'/api/v1/works/{work}/watching').json()['baseline'] is None
        assert other_client.get(f'/api/v1/works/{other}/watching').json()['baseline']['watch_time'] == wt('month', '2010-08')
        assert restored.state.collections.provider is None
    bad = copy.deepcopy(document)
    bad['history']['import_identities'][0]['import_id'] = str(uuid4())
    with pytest.raises(PortabilityError):
        validate_document(bad)


def test_0006_migration_keeps_old_data(imports, tmp_path):
    from app.cli import migrate_production
    import sqlite3
    app, client, work, _ = imports
    assert record(client, work, wt('year', '2018')).status_code == 201
    document = export_database(app.state.database.path)
    directory = tmp_path / 'old'
    directory.mkdir()
    target = directory / 'anitrace.sqlite3'
    import_document(document, target)
    command.downgrade(migration_config(target), '0006_watching_actions')
    backup = migrate_production(Settings(data_dir=directory))
    assert backup is not None
    with sqlite3.connect(backup) as connection:
        assert connection.execute('SELECT version_num FROM alembic_version').fetchone()[0] == '0006_watching_actions'
    assert export_database(target)['works'] == document['works']
    assert export_database(target)['history'] == document['history']
    database = Database(target)
    assert database.is_ready()
    database.engine.dispose()


def test_ten_thousand_candidates_are_bounded_and_atomic(imports):
    from sqlalchemy import insert
    app, client, work, other = imports
    ids = [str(uuid4()) for _ in range(9999)]
    now = utc_now()
    with app.state.database.sessions.begin() as session:
        session.execute(insert(Work), [dict(id=key, bangumi_subject_id=100000 + index,
            name=f'Old work {index}', name_cn='', summary='', created_at=now, metadata_checked_at=now)
            for index, key in enumerate(ids)])
        session.execute(insert(CollectionSnapshot), [dict(work_id=key, present=True, status='completed',
            revision=1, missing_runs=0) for key in ids])
    response = client.post(ROOT, json={'source': 'bangumi_baseline', 'mode': 'preview'})
    assert response.status_code == 422 and response.json()['error']['code'] == 'HISTORY_LIMIT_EXCEEDED'
    with app.state.database.sessions.begin() as session:
        row = session.get(CollectionSnapshot, other)
        row.present, row.status = False, None
    page = start(client)
    assert page['total'] == 10000 and page['counts']['create_baseline'] == 10000 and len(page['items']) == 24
    assert commit(client, page).json()['created'] == 10000
    with app.state.database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(WatchBaseline)) == 10000
        assert session.scalar(select(func.count()).select_from(HistoryImportIdentity)) == 10000
    document = export_database(app.state.database.path)
    assert len(document['history']['baselines']) == len(document['history']['import_identities']) == 10000
    assert validate_document(document)['history'] == document['history']
