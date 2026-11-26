"""P3 acceptance at the real HTTP/provider/database boundary; no external network."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import secrets
import threading
from uuid import uuid4

from alembic import command
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import select, text

from app.cli import initialize_production, migrate_production
from app.config import Settings
from app.db.models import MediaBinding, MediaObservation, Work
from app.db.session import Database, migration_config
from app.main import create_app
from app.providers.emby import Emby, EmbyError, Item
from app.services.emby import observe
from test_foundation import add_work


def item(key, kind, **values):
    return dict(Id=key, Name=f'合成 {key}', Type=kind, LocationType='FileSystem', **values)


class ServerFixture:
    def __init__(self):
        self.server_id = 'server-A'
        self.rows = {
            'movie': item('movie', 'Movie', ProviderIds={'Tmdb': '321'}),
            'series': item('series', 'Series', ProviderIds={'Tmdb': '123'}, ProductionYear=2024),
            's1': item('s1', 'Season', SeriesId='series', IndexNumber=1),
            's2': item('s2', 'Season', SeriesId='series', IndexNumber=2),
            'ep1': item('ep1', 'Episode', SeasonId='s1', ParentIndexNumber=1, IndexNumber=1),
        }
        self.requests = []
        self.failure = None
        self.page_failure = False
        self.duplicate = False
        self.total_change = False
        self.block = None
        self.release = None
        self.change_during_scan = False

    def handle(self, request):
        self.requests.append(request)
        assert request.method == 'GET'
        assert request.headers['X-Emby-Token'] == 'synthetic-emby'
        assert 'token' not in str(request.url).lower()
        assert 'PlaybackInfo' not in request.url.path and 'Videos' not in request.url.path
        if self.failure:
            return httpx.Response(self.failure, json={'private': 'must never escape'})
        path = request.url.path.removeprefix('/emby/')
        if path == 'System/Info':
            return httpx.Response(200, json={'Id': self.server_id, 'ServerName': '合成测试库'})
        if path == 'Library/MediaFolders':
            return httpx.Response(200, json={'Items': [item('library', 'CollectionFolder')], 'TotalRecordCount': 1})
        if path.endswith('/Ancestors'):
            key = path.split('/')[1]
            return httpx.Response(200, json=[item('other' if key.startswith('outside') else 'library', 'CollectionFolder')])
        assert path == 'Items', path
        params = dict(request.url.params)
        rows = list(self.rows.values())
        if 'Ids' in params:
            rows = [x for x in rows if x['Id'] == params['Ids']]
        elif params.get('IncludeItemTypes') == 'Season':
            rows = [x for x in rows if x.get('SeriesId') == params['ParentId']]
        elif params.get('IncludeItemTypes') == 'Episode':
            if self.block:
                self.block.set(); self.release.wait(getattr(self, 'block_timeout', 5))
            if self.change_during_scan:
                self.server_id = 'server-B'
            rows = [x for x in rows if x.get('SeasonId') == params['ParentId']]
        else:
            rows = [x for x in rows if x['Type'] in params.get('IncludeItemTypes', '').split(',')]
            if params.get('ParentId') == 'library':
                rows = [x for x in rows if not x['Id'].startswith('outside')]
            if 'AnyProviderIdEquals' in params:
                rows = [x for x in rows if x.get('ProviderIds', {}).get('Tmdb') == params['AnyProviderIdEquals'].split('.')[1]]
        offset = int(params['StartIndex'])
        if offset and self.page_failure:
            return httpx.Response(503)
        total = len(rows) + (1 if offset and self.total_change else 0)
        values = rows[offset:offset + 100]
        if offset and self.duplicate and values:
            values[0] = rows[0]
        return httpx.Response(200, json={'Items': values, 'TotalRecordCount': total})

    def provider(self, libraries=()):
        return Emby('http://fixture.invalid', 'synthetic-emby', libraries, transport=httpx.MockTransport(self.handle))


@pytest.fixture
def media_app(tmp_path):
    settings = Settings(data_dir=tmp_path, environment='development', public_origin='http://testserver',
        admin_username='admin', password_hash=PasswordHasher().hash('synthetic'), agent_token=secrets.token_urlsafe(32),
        emby_base_url='http://fixture.invalid', emby_token='synthetic-emby', auto_sync=False,
        emby_web_url='https://media.example/web/index.html#!/item?id={item_id}&serverId={server_id}')
    initialize_production(settings)
    fixture = ServerFixture()
    app = create_app(settings=settings, emby=fixture.provider())
    with app.state.database.sessions() as session:
        work_id = add_work(session)
        session.commit()
    with TestClient(app, headers={'Authorization': f'Bearer {settings.agent_token}'}) as client:
        yield app, client, fixture, work_id


def bind(case, *targets):
    _, client, _, work_id = case
    return client.put(f'/api/v1/works/{work_id}/bindings', json={'targets': [
        {'kind': 'season' if key.startswith('s') else 'movie', 'emby_item_id': key,
         'episode_start': start, 'episode_end': end} for key, start, end in targets]})


def scan(case):
    app, client, _, _ = case
    response = client.post('/api/v1/sync/emby', json={})
    assert response.status_code == 202, response.text
    app.state.media.executor.submit(lambda: None).result(timeout=10)
    return client.get('/api/v1/operations/' + response.json()['id']).json()


def detail(case):
    return case[1].get('/api/v1/works/' + case[3]).json()


def test_candidate_binding_season_and_agent_chain(media_app):
    app, client, fixture, work_id = media_app
    candidates = client.get('/api/v1/media/candidates', params={'work_id': work_id}).json()
    assert {x['kind'] for x in candidates['items']} == {'movie', 'series'}
    assert detail(media_app)['media']['state'] == 'unlinked'
    assert client.get('/api/v1/media/series/series/seasons').json()['items'][1]['tmdb_id'] == '123'
    # Series cannot be passed as a season; remote identity cannot be injected.
    assert bind(media_app, ('series', None, None)).status_code == 422
    assert client.put(f'/api/v1/works/{work_id}/bindings', json={'targets': [{'kind': 'movie', 'emby_item_id': 'movie', 'emby_server_id': 'forged'}]}).status_code == 422
    assert client.put(f'/api/v1/works/{work_id}/resource', json={'source_url': 'https://example.org/current', 'note': '保留', 'source_title': '[raw] 1080p', 'tags': {'resolution': '720p'}}).status_code == 200
    assert bind(media_app, ('s2', None, None)).status_code == 200
    assert detail(media_app)['media']['state'] == 'unknown'
    assert scan(media_app)['state'] == 'succeeded'
    work = detail(media_app)
    assert work['media']['state'] == 'absent'  # s1's episode does not prove s2.
    assert not work['links']['emby']
    assert work['links']['tmdb'][0]['url'] == 'https://www.themoviedb.org/tv/123/season/2'
    assert bind(media_app, ('s1', None, None), ('movie', None, None)).status_code == 200
    assert scan(media_app)['state'] == 'succeeded'
    work = detail(media_app)
    assert work['media']['state'] == 'present' and len(work['links']['emby']) == 2
    assert 'serverId=server-A' in work['links']['emby'][0]['url']
    assert work['resource']['tags']['resolution'] == '720p'
    assert work['collection']['revision'] == 3
    # Atomic validation failure retains both relations.
    assert bind(media_app, ('movie', None, None), ('s-missing', None, None)).status_code == 422
    assert len(detail(media_app)['bindings']) == 2
    fixture.rows['outside'] = item('outside', 'Movie')
    assert bind(media_app, ('outside', None, None)).status_code == 502
    assert len(detail(media_app)['bindings']) == 2
    assert bind(media_app).status_code == 200
    assert detail(media_app)['media']['state'] == 'unlinked'
    assert detail(media_app)['resource']['note'] == '保留'
    assert 'synthetic-emby' not in str(work)


def test_range_merged_files_virtual_and_unknown(media_app):
    _, _, fixture, _ = media_app
    fixture.rows['ep1']['IndexNumberEnd'] = 2
    assert bind(media_app, ('s1', 2, 12)).status_code == 200
    scan(media_app)
    assert detail(media_app)['media']['state'] == 'present'
    bind(media_app, ('s1', 3, 12)); scan(media_app)
    assert detail(media_app)['media']['state'] == 'absent'
    fixture.rows['ep1'].pop('IndexNumber')
    scan(media_app)
    assert detail(media_app)['media']['state'] == 'unknown'
    fixture.rows['ep1']['LocationType'] = 'Virtual'
    scan(media_app)
    assert detail(media_app)['media']['state'] == 'absent'
    fixture.rows['ep1']['LocationType'] = 'Remote'
    fixture.rows['ep1']['IndexNumber'] = 0
    fixture.rows['ep1']['IndexNumberEnd'] = 1
    bind(media_app, ('s1', 0, 0)); scan(media_app)
    assert detail(media_app)['media']['state'] == 'present'
    # Movie virtual placeholders cannot prove actual media.
    fixture.rows['movie']['LocationType'] = 'Virtual'
    bind(media_app, ('movie', None, None)); scan(media_app)
    assert detail(media_app)['media']['state'] == 'absent'


@pytest.mark.parametrize('failure', [401, 503, 302])
def test_failure_retains_last_known_and_source(media_app, failure):
    _, _, fixture, _ = media_app
    bind(media_app, ('s1', None, None)); scan(media_app)
    old = detail(media_app)['media']
    fixture.failure = failure
    assert scan(media_app)['state'] == 'failed'
    current = detail(media_app)
    assert current['media']['state'] == 'unknown'
    assert current['media']['last_known_state'] == 'present'
    assert current['media']['checked_at'] == old['checked_at']
    assert not current['links']['emby'] and len(current['bindings']) == 1


@pytest.mark.parametrize('mode', ['page_failure', 'duplicate', 'total_change'])
def test_complete_paging_before_observation_commit(media_app, mode):
    _, _, fixture, _ = media_app
    fixture.rows.update({f'e{i}': item(f'e{i}', 'Episode', SeasonId='s1', IndexNumber=i) for i in range(102)})
    bind(media_app, ('s1', None, None)); scan(media_app)
    old = detail(media_app)['media']['checked_at']
    setattr(fixture, mode, True)
    assert scan(media_app)['state'] == 'failed'
    current = detail(media_app)
    assert current['media']['state'] == 'unknown' and current['media']['checked_at'] == old
    assert current['media']['last_known_state'] == 'present'


def test_aggregation_expiry_and_filter_before_pagination(media_app):
    app, client, fixture, key = media_app
    with app.state.database.sessions() as session:
        second = add_work_with_subject(session, 234567)
        third = add_work_with_subject(session, 345678)
        session.commit()
    bind(media_app, ('s1', None, None), ('s2', None, None)); scan(media_app)
    response = client.get('/api/v1/collections?status=watching&media=present&limit=1&offset=0').json()
    assert response['total'] == 1 and response['items'][0]['id'] == key
    assert client.get('/api/v1/collections?status=watching&media=absent').json()['total'] == 0
    with app.state.database.sessions() as session:
        for row in session.scalars(select(MediaObservation)):
            row.checked_at = (datetime.now(timezone.utc) - timedelta(days=1, hours=2)).isoformat()
        session.commit()
    current = detail(media_app)
    assert current['media']['state'] == 'unknown' and current['media']['stale'] is True
    assert not current['links']['emby']
    assert client.get('/api/v1/collections?status=watching&media=present').json()['total'] == 0
    assert client.get('/api/v1/collections?status=watching&media=absent').json()['total'] == 0


def add_work_with_subject(session, subject):
    from app.db.models import CollectionSnapshot
    key = str(uuid4())
    session.add(Work(id=key, bangumi_subject_id=subject, name='Fixture', name_cn='合成作品', summary='',
        metadata_checked_at='2026-10-26T00:00:00Z', created_at='2026-10-26T00:00:00Z'))
    session.flush()
    session.add(CollectionSnapshot(work_id=key, present=True, status='watching', revision=1, missing_runs=0, first_collected_locally_at='2026-10-26T00:00:00Z'))
    session.flush()
    return key


def test_rebuild_unique_ambiguous_and_server_change(media_app):
    app, client, fixture, work_id = media_app
    bind(media_app, ('s1', 1, 5)); scan(media_app)
    fixture.rows['s-new'] = fixture.rows.pop('s1') | {'Id': 's-new'}
    fixture.rows['ep1']['SeasonId'] = 's-new'
    assert scan(media_app)['state'] == 'succeeded'
    assert detail(media_app)['bindings'][0]['emby_item_id'] == 's-new'
    assert detail(media_app)['bindings'][0]['episode_start'] == 1
    fixture.rows.pop('s-new')
    fixture.rows['s-a'] = item('s-a', 'Season', SeriesId='series', IndexNumber=1)
    fixture.rows['s-b'] = item('s-b', 'Season', SeriesId='series', IndexNumber=1)
    scan(media_app)
    assert detail(media_app)['media']['state'] == 'unknown'
    assert detail(media_app)['bindings'][0]['emby_item_id'] == 's-new'
    fixture.server_id = 'server-B'
    scan(media_app)
    assert detail(media_app)['media']['state'] == 'unknown'
    assert detail(media_app)['bindings'][0]['emby_server_id'] == 'server-A'
    # Only an explicit replacement can confirm targets on the new server.
    bind(media_app, ('s-a', None, None)); scan(media_app)
    assert detail(media_app)['bindings'][0]['emby_server_id'] == 'server-B'


def test_identity_changes_mid_scan_never_commit_positive(media_app):
    _, _, fixture, _ = media_app
    bind(media_app, ('s1', None, None))
    fixture.change_during_scan = True
    assert scan(media_app)['state'] == 'failed'
    assert detail(media_app)['media']['state'] == 'unknown'


def test_coalesced_tasks_and_restart_persistence(media_app):
    app, client, fixture, key = media_app
    bind(media_app, ('s1', None, None))
    fixture.block, fixture.release = threading.Event(), threading.Event()
    first = client.post('/api/v1/sync/emby', json={}).json()
    assert fixture.block.wait(5)
    second = client.post('/api/v1/sync/emby', json={}).json()
    assert first['id'] == second['id']
    fixture.release.set()
    app.state.media.executor.submit(lambda: None).result(timeout=10)
    with TestClient(create_app(settings=app.state.settings, emby=fixture.provider()), headers={'Authorization': f'Bearer {app.state.settings.agent_token}'}) as restarted:
        assert restarted.get(f'/api/v1/works/{key}').json()['media']['state'] == 'present'
    changed = replace(app.state.settings, emby_token='rotated-synthetic')
    with TestClient(create_app(settings=changed, emby=fixture.provider()), headers={'Authorization': f'Bearer {changed.agent_token}'}) as restarted:
        assert restarted.get(f'/api/v1/works/{key}').json()['media']['state'] == 'unknown'
        assert restarted.get('/api/v1/integrations').json()[1]['error_code'] == 'SYNC_REQUIRED'


@pytest.mark.parametrize('value', [
    {'kind': 'movie', 'emby_item_id': 'movie', 'episode_start': 0, 'episode_end': 1},
    {'kind': 'season', 'emby_item_id': 's1', 'episode_start': 1},
    {'kind': 'season', 'emby_item_id': 's1', 'episode_start': 3, 'episode_end': 2},
    {'kind': 'season', 'emby_item_id': 's1', 'episode_start': True, 'episode_end': 2},
    {'kind': 'series', 'emby_item_id': 'series'},
    {'kind': 'movie', 'emby_item_id': 'http://evil'},
])
def test_bad_binding_input_never_changes_saved_targets(media_app, value):
    _, client, fixture, key = media_app
    bind(media_app, ('movie', None, None))
    count = len(fixture.requests)
    assert client.put(f'/api/v1/works/{key}/bindings', json={'targets': [value]}).status_code == 422
    assert len(fixture.requests) == count
    assert detail(media_app)['bindings'][0]['emby_item_id'] == 'movie'


def test_auth_and_read_only_openapi(media_app):
    app, client, fixture, key = media_app
    before = len(fixture.requests)
    headers = dict(client.headers)
    client.headers.pop('authorization')
    for path in [f'/media/candidates?work_id={key}', '/media/series/series/seasons']:
        assert client.get('/api/v1' + path).status_code == 401
    assert client.put(f'/api/v1/works/{key}/bindings', json={'targets': []}).status_code == 401
    assert client.post('/api/v1/sync/emby', json={}).status_code == 401
    assert len(fixture.requests) == before
    login = client.post('/api/v1/auth/login', headers={'Origin': 'http://testserver'}, json={'username': 'admin', 'password': 'synthetic'})
    assert login.status_code == 200
    assert client.put(f'/api/v1/works/{key}/bindings', json={'targets': []}).status_code == 403
    csrf = login.json()['csrf_token']
    assert client.put(f'/api/v1/works/{key}/bindings', headers={'Origin': 'http://testserver', 'X-CSRF-Token': csrf}, json={'targets': []}).status_code == 200
    schema = client.get('/api/v1/openapi.json').json()
    assert schema['paths']['/api/v1/media/candidates']['get']['security']
    assert 'emby_token' not in str(schema)


def test_transport_redirect_size_malformed_and_whitelist():
    for response in [httpx.Response(302, headers={'Location': 'http://evil.invalid'}), httpx.Response(200, text='x' * 2_000_001), httpx.Response(200, json={})]:
        requests = []
        def handle(request):
            requests.append(request)
            return response
        provider = Emby('https://fixture.invalid/emby', 'synthetic', transport=httpx.MockTransport(handle))
        with pytest.raises(EmbyError): provider.server()
        assert len(requests) == 1
        assert requests[0].url.path == '/emby/System/Info'
        provider.close()
    fixture = ServerFixture()
    provider = fixture.provider(('missing-library',))
    with pytest.raises(EmbyError) as error: provider.libraries()
    assert error.value.code == 'LIBRARY_UNAVAILABLE'
    provider.close()


def test_migration_from_p2_preserves_resource_and_identity(tmp_path):
    from app.db.models import ResourceNote
    settings = Settings(data_dir=tmp_path)
    # Construct the actual previous schema, then exercise the supported backup migration.
    path = settings.database_path
    command.upgrade(migration_config(path), '0003_p0_foundation')
    database = Database(path)
    with database.sessions() as session:
        from app.db.models import Instance
        session.get(Instance, 1).mode = 'production'
        # Use the frozen P2 schema, rather than a newer ORM column list.
        key = str(uuid4())
        session.execute(text("INSERT INTO works(id,bangumi_subject_id,name,name_cn,summary,metadata_checked_at,created_at) "
            "VALUES(:id,123456,'Fixture','临时作品','keep','2026-10-26T00:00:00Z','2026-10-26T00:00:00Z')"), {'id':key})
        session.execute(text("INSERT INTO collection_snapshots(work_id,present,status,revision,missing_runs,confirmed_at,first_collected_locally_at) "
            "VALUES(:id,1,'watching',3,0,'2026-10-26T00:00:00Z','2026-10-26T00:00:00Z')"), {'id':key})
        session.add(ResourceNote(work_id=key, source_url=None, note='保留', source_title='raw 1080p', tags={'resolution': '720p'}, updated_at='2026-10-26T00:00:00Z'))
        session.commit()
    database.engine.dispose()
    backup = migrate_production(settings)
    assert backup.is_file()
    database = Database(path)
    with database.sessions() as session:
        assert session.get(ResourceNote, key).tags['resolution'] == '720p'
        assert session.get(Work, key).bangumi_subject_id == 123456
        assert list(session.scalars(select(MediaBinding))) == []
    with database.engine.connect() as connection:
        assert connection.execute(text('PRAGMA foreign_key_check')).all() == []
        assert connection.execute(text('PRAGMA integrity_check')).scalar() == 'ok'
    database.engine.dispose()


def test_two_ranges_aggregate_and_only_scan_season_once(media_app):
    _, _, fixture, _ = media_app
    bind(media_app, ('s1', 0, 1), ('s1', 10, 12))
    before = len(fixture.requests)
    scan(media_app)
    calls = fixture.requests[before:]
    assert sum(x.url.params.get('IncludeItemTypes') == 'Episode' for x in calls) == 1
    assert detail(media_app)['media']['state'] == 'present'
    # A failed companion never hides an independently fresh positive, and never gets its link.
    bind(media_app, ('s1', None, None), ('s2', None, None))
    scan(media_app)
    fixture.rows['s2']['SeriesId'] = None
    scan(media_app)
    result = detail(media_app)
    assert result['media']['state'] == 'present'
    assert len(result['links']['emby']) == 1


def test_no_web_template_no_config_and_unstable_tmdb(media_app):
    app, client, fixture, key = media_app
    bind(media_app, ('movie', None, None)); scan(media_app)
    with TestClient(create_app(settings=replace(app.state.settings, emby_web_url='https://media.example'), emby=fixture.provider()),
                    headers={'Authorization': f'Bearer {app.state.settings.agent_token}'}) as plain:
        assert plain.get(f'/api/v1/works/{key}').json()['links']['emby'] == []
    with TestClient(create_app(settings=replace(app.state.settings, emby_token=None, emby_base_url=None)),
                    headers={'Authorization': f'Bearer {app.state.settings.agent_token}'}) as unconfigured:
        assert unconfigured.post('/api/v1/sync/emby', json={}).status_code == 503
        assert unconfigured.get(f'/api/v1/works/{key}').json()['media']['state'] == 'unknown'
        # Unlink remains a purely local action even without configuration.
        assert unconfigured.put(f'/api/v1/works/{key}/bindings', json={'targets': []}).status_code == 200
    fixture.rows['movie'].pop('ProviderIds')
    bind(media_app, ('movie', None, None)); scan(media_app)
    fixture.rows.pop('movie')
    scan(media_app)
    assert detail(media_app)['media']['state'] == 'unknown'
    assert detail(media_app)['bindings'][0]['tmdb_id'] is None


def test_protocol_rate_limit_timeout_wrong_server_and_shutdown():
    calls = []
    def limited(request):
        calls.append(request)
        return httpx.Response(429, headers={'Retry-After': '120'})
    provider = Emby('http://fixture.invalid', 'synthetic', transport=httpx.MockTransport(limited))
    with pytest.raises(EmbyError) as first: provider.server()
    assert first.value.code == 'RATE_LIMITED' and first.value.retry_after >= 120
    with pytest.raises(EmbyError) as cooling: provider.server()
    assert cooling.value.retry_after >= 119
    assert len(calls) == 1
    provider.close()
    def timeout(request): raise httpx.ReadTimeout('synthetic', request=request)
    provider = Emby('http://fixture.invalid', 'synthetic', transport=httpx.MockTransport(timeout))
    with pytest.raises(EmbyError): provider.server()
    provider.close()
    fixture = ServerFixture()
    fixture.rows['movie']['ServerId'] = 'forged'
    provider = fixture.provider()
    provider.server()
    with pytest.raises(EmbyError) as error: provider.all_items(Ids='movie')
    assert error.value.code == 'IDENTITY_CHANGED'
    provider.stop.set()
    count = len(fixture.requests)
    with pytest.raises(EmbyError) as error: provider.server()
    assert error.value.code == 'SYNC_INTERRUPTED' and len(fixture.requests) == count
    provider.close()


def test_binding_constraints_reject_invalid_season_and_cascade_observation(media_app):
    from sqlalchemy.exc import IntegrityError
    app, _, _, key = media_app
    bind(media_app, ('s1', None, None)); scan(media_app)
    with app.state.database.sessions() as session:
        row = session.scalar(select(MediaBinding))
        row.episode_start, row.episode_end = 10, 5
        with pytest.raises(IntegrityError): session.commit()
        session.rollback()
    bind(media_app)
    with app.state.database.sessions() as session:
        assert list(session.scalars(select(MediaObservation))) == []


def test_full_agent_chain_by_bangumi_without_ui_and_partial_failure(media_app):
    from test_collections import Fake
    app, client, fixture, _ = media_app
    bangumi = Fake()
    app.state.collections.provider = bangumi
    response = client.get('/api/v1/works/by-bangumi/987654')
    assert response.status_code == 200, response.text
    work = response.json()
    key = work['id']
    assert work['collection']['present'] is False
    assert client.put(f'/api/v1/works/{key}/resource', json={'source_url': 'https://example.org/current', 'note': 'agent-current'}).status_code == 200
    fixture.failure = 503
    assert client.put(f'/api/v1/works/{key}/bindings', json={'targets': [{'kind': 'movie', 'emby_item_id': 'movie'}]}).status_code == 502
    current = client.get(f'/api/v1/works/{key}').json()
    assert current['resource']['note'] == 'agent-current' and current['bindings'] == []
    fixture.failure = None
    assert client.put(f'/api/v1/works/{key}/bindings', json={'targets': [{'kind': 'movie', 'emby_item_id': 'movie'}]}).status_code == 200
    assert scan(media_app)['state'] == 'succeeded'
    result = client.get(f'/api/v1/works/{key}').json()
    assert result['media']['state'] == 'present' and result['media']['checked_at']
    assert result['collection']['present'] is False and bangumi.writes == []


def test_web_link_configuration_is_explicit_and_credential_free(monkeypatch, tmp_path):
    from app.config import ConfigurationError
    from app.services.work_links import emby_browser_url
    password_file = tmp_path / 'synthetic-hash'
    password_file.write_text(PasswordHasher().hash('synthetic'))
    monkeypatch.setenv('ANITRACE_PUBLIC_ORIGIN', 'https://app.example')
    monkeypatch.setenv('ANITRACE_ADMIN_USERNAME', 'admin')
    monkeypatch.setenv('ANITRACE_ADMIN_PASSWORD_HASH_FILE', str(password_file))
    for key in ['ANITRACE_BANGUMI_TOKEN_FILE','ANITRACE_BANGUMI_USER_AGENT','ANITRACE_EMBY_TOKEN_FILE','ANITRACE_EMBY_BASE_URL','ANITRACE_AGENT_TOKEN_FILE']:
        monkeypatch.delenv(key, raising=False)
    template = 'https://media.example/web/index.html#!/item?id={item_id}&serverId={server_id}'
    monkeypatch.setenv('ANITRACE_EMBY_WEB_URL', template)
    assert Settings.from_env().emby_web_url == template
    assert emby_browser_url(template, 'server&other=x', 'item?x') == 'https://media.example/web/index.html#!/item?id=item%3Fx&serverId=server%26other%3Dx'
    assert emby_browser_url('https://media.example', 's', 'i') == ''
    for bad in ['https://user:password@media.example', template + '&api_key=synthetic', template + '&token=synthetic', 'javascript:alert(1)', 'https://media.example/{unknown}']:
        monkeypatch.setenv('ANITRACE_EMBY_WEB_URL', bad)
        with pytest.raises(ConfigurationError): Settings.from_env()


def test_rotated_credentials_resume_automatic_check_after_auth_failure(media_app):
    from app.db.models import ProviderState
    app, _, fixture, _ = media_app
    bind(media_app, ('movie', None, None)); scan(media_app)
    fixture.failure = 401
    assert scan(media_app)['state'] == 'failed'
    # A recent attempt with the old credential must not postpone recovery for a day.
    from app.db.models import AssociationJob
    from app.services.resources import utc_now
    with app.state.database.sessions.begin() as db:
        db.get(AssociationJob, 'emby').attempted_at = utc_now()
    event = threading.Event()
    fixture.failure = None
    def handle(request):
        event.set()
        return fixture.handle(request)
    settings = replace(app.state.settings, emby_token='rotated-synthetic', auto_sync=True, sync_interval_seconds=3600)
    provider = Emby('http://fixture.invalid', 'synthetic-emby', transport=httpx.MockTransport(handle))
    resumed = create_app(settings=settings, emby=provider)
    with TestClient(resumed):
        assert event.wait(5)
        resumed.state.media.executor.submit(lambda: None).result(timeout=5)
        with resumed.state.database.sessions() as session:
            assert session.get(ProviderState, 'emby').error_code is None


def test_restart_interrupts_scan_without_replaying_and_keeps_confirmed_media(media_app):
    from app.db.models import Operation
    from app.services.resources import utc_now
    app, client, fixture, key = media_app
    bind(media_app, ('movie', None, None)); scan(media_app)
    old = detail(media_app)['media']['checked_at']
    op_id = str(uuid4())
    with app.state.database.sessions() as session:
        session.add(Operation(id=op_id, kind='emby_sync', state='running', created_at=utc_now()))
        session.commit()
    before = len(fixture.requests)
    with TestClient(create_app(settings=app.state.settings, emby=fixture.provider()),
                    headers={'Authorization': f'Bearer {app.state.settings.agent_token}'}) as restarted:
        result = restarted.get('/api/v1/operations/' + op_id).json()
        assert result['state'] == 'failed' and result['error']['code'] == 'SYNC_INTERRUPTED'
        assert restarted.get(f'/api/v1/works/{key}').json()['media']['checked_at'] == old
    assert len(fixture.requests) == before


def test_scope_only_requires_folder_identity_and_rejects_invalid_series(media_app):
    _, _, fixture, _ = media_app
    def handle(request):
        if request.url.path.endswith('/Library/MediaFolders'):
            return httpx.Response(200, json={'Items': [{'Id': 'library'}], 'TotalRecordCount': 1})
        if request.url.path.endswith('/Ancestors'):
            return httpx.Response(200, json=[{'Id': 'library'}])
        return fixture.handle(request)
    provider = Emby('http://fixture.invalid', 'synthetic-emby', transport=httpx.MockTransport(handle))
    assert provider.libraries() == ['library']
    assert provider.item('movie', ['library']).Id == 'movie'
    provider.close()
    fixture.rows['s1']['SeriesId'] = 'movie'
    assert bind(media_app, ('s1', None, None)).status_code == 502
    assert detail(media_app)['bindings'] == []
