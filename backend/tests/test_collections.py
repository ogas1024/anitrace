from dataclasses import replace
import secrets
import threading
from uuid import uuid4

import httpx
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select

from app.cli import initialize_production
from app.config import Settings
from app.db.models import CollectionSnapshot, Operation, ProviderState, ResourceNote, WatchRecord, Work
from app.main import create_app
from app.providers.bangumi import CollectionPage, Identity, ProviderError, RemoteCollection, SearchPage, Subject
from test_bangumi_provider import collection, make, slim


class Fake:
    def __init__(self):
        self.rows = {101: collection(101, 1)}
        self.identity = 7
        self.fail_page = False
        self.duplicate = False
        self.changing_total = False
        self.write_failure = None
        self.unreadable = False
        self.writes = []
        self.auth_failed = False
        self.block = None
        self.release = None
    def close(self): pass
    def me(self, **kwargs):
        return Identity(id=self.identity, username='fixture')
    def collections(self, username, offset):
        if self.block:
            self.block.set(); self.release.wait(5)
        if self.fail_page and offset >= 50:
            raise ProviderError()
        data = list(self.rows.values())[offset:offset + 50]
        if self.duplicate and offset:
            data[0] = next(iter(self.rows.values()))
        return CollectionPage(total=len(self.rows) + (1 if self.changing_total and offset else 0), limit=50, offset=offset, data=[RemoteCollection.model_validate(x) for x in data])
    def collection(self, username, subject_id, **kwargs):
        if self.unreadable:
            raise ProviderError()
        row = self.rows.get(subject_id)
        return RemoteCollection.model_validate(row) if row else None
    def subject(self, subject_id):
        return Subject.model_validate(slim(subject_id) | {'summary': '完整简介', 'rating': {'score': 8.3, 'total': 100, 'rank': 8}})
    def search(self, q, limit, offset):
        return SearchPage(total=1, limit=limit, offset=offset, data=[self.subject(999)])
    def write(self, subject_id, status, **kwargs):
        self.writes.append((subject_id, status, kwargs['exists']))
        from app.providers.bangumi import TYPES
        if self.write_failure == 'reject':
            raise ProviderError(503, 'PROVIDER_AUTH_FAILED', 'synthetic refusal')
        self.rows[subject_id] = collection(subject_id, TYPES[status])
        if self.write_failure == 'lost':
            self.unreadable = True
            raise ProviderError(uncertain=True)


@pytest.fixture
def app(tmp_path):
    settings = Settings(data_dir=tmp_path, environment='development', public_origin='http://testserver', admin_username='admin',
        password_hash=PasswordHasher().hash('synthetic'), bangumi_token='synthetic', bangumi_user_agent='ogas/AniTrace/0.1.0',
        agent_token=secrets.token_urlsafe(32), auto_sync=False)
    initialize_production(settings)
    fake = Fake()
    application = create_app(settings=settings, bangumi=fake)
    with TestClient(application, headers={'Authorization': f'Bearer {settings.agent_token}'}) as client:
        yield application, client, fake


def sync(app):
    application, client, _ = app
    response = client.post('/api/v1/sync/bangumi', json={})
    assert response.status_code == 202
    key = response.json()['id']
    # An executor barrier completes all previously queued tasks, without sleeps.
    application.state.collections.executor.submit(lambda: None).result(timeout=5)
    return client.get(f'/api/v1/operations/{key}').json()


def work(client, subject_id=101):
    return client.get(f'/api/v1/works/by-bangumi/{subject_id}').json()


def put(client, value, status='watching', key=None):
    return client.put(f"/api/v1/works/{value['id']}/collection", json={'status': status, 'expected_revision': value['collection']['revision']}, headers={'Idempotency-Key': key or str(uuid4())})


def test_full_flow_search_no_collection_type_only_and_preserved_resource(app):
    application, client, fake = app
    before = client.get('/api/v1/search', params={'q': 'fixture'}).json()['items'][0]
    assert before['collection'] == {'present': False, 'status': None, 'revision': 0}
    assert put(client, before).status_code == 409
    assert sync(app)['state'] == 'succeeded'
    searched = work(client, 999)
    resource = {'source_url': 'https://example.org/keep', 'note': 'manual', 'source_title': '[keep]', 'tags': {'resolution': '720p'}}
    assert client.put(f"/api/v1/works/{searched['id']}/resource", json=resource).status_code == 200
    for state in ['wish', 'watching', 'completed', 'on_hold', 'dropped']:
        response = put(client, work(client, 999), state)
        assert response.status_code == 200, response.text
        assert response.json()['work']['collection']['status'] == state
    assert fake.writes[0] == (999, 'wish', False)
    assert all(value[2] for value in fake.writes[1:])
    detail = work(client, 999)
    assert detail['resource']['tags']['resolution'] == '720p'
    assert detail['resource']['note'] == 'manual'
    assert detail['media']['state'] == 'unlinked'


@pytest.mark.parametrize('failure', ['fail_page', 'duplicate', 'changing_total'])
def test_failed_scan_is_atomic_and_preserves_last_success_and_missing(app, failure):
    application, client, fake = app
    assert sync(app)['state'] == 'succeeded'
    initial = client.get('/api/v1/integrations').json()[0]['last_success_at']
    old = work(client)
    fake.rows = {n: collection(n, n % 5 + 1) for n in range(200, 251)}
    setattr(fake, failure, True)
    assert sync(app)['state'] == 'failed'
    with application.state.database.sessions() as session:
        assert session.get(CollectionSnapshot, old['id']).missing_runs == 0
        assert session.scalar(select(Work).where(Work.bangumi_subject_id == 200)) is None
        assert session.get(ProviderState, 'bangumi').last_success_at == initial


def test_missing_two_successes_revision_and_work_identity_preserved(app):
    application, client, fake = app
    sync(app)
    old = work(client)
    rev = old['collection']['revision']
    sync(app)
    assert work(client)['collection']['revision'] == rev
    fake.rows.clear()
    sync(app)
    assert work(client)['collection']['present']
    sync(app)
    assert not work(client)['collection']['present']
    fake.rows[101] = collection(101, 2)
    sync(app)
    assert work(client)['id'] == old['id']
    assert work(client)['collection']['status'] == 'completed'


def test_idempotency_conflicts_revision_and_remote_preflight(app):
    _, client, fake = app
    sync(app)
    old = work(client)
    key = str(uuid4())
    result = put(client, old, key=key)
    assert result.status_code == 200
    assert put(client, old, key=key).json() == result.json()
    assert len(fake.writes) == 1
    assert put(client, old, 'completed', key).json()['error']['code'] == 'IDEMPOTENCY_CONFLICT'
    assert put(client, old).json()['error']['code'] == 'REVISION_CONFLICT'
    current = work(client)
    fake.rows[101]['type'] = 2
    result = put(client, current, 'dropped')
    assert result.status_code == 409
    assert result.json()['error']['code'] == 'STATE_CHANGED'
    assert work(client)['collection']['status'] == 'completed'
    assert len(fake.writes) == 1


def test_uncertain_recovery_no_replay_and_original_result_snapshot(app):
    application, client, fake = app
    sync(app)
    old = work(client)
    key = str(uuid4())
    fake.write_failure = 'lost'
    result = put(client, old, key=key)
    assert result.status_code == 202
    operation_id = result.json()['id']
    assert work(client)['collection']['status'] == 'wish'
    assert put(client, old).json()['error']['code'] == 'BUSY'
    assert client.get(f'/api/v1/operations/by-request-key/{key}').json()['id'] == operation_id
    for _ in range(4):
        application.state.collections.confirm_pending(automatic=True)
    assert len(fake.writes) == 1
    fake.unreadable = False
    application.state.collections.confirm_pending(automatic=False)
    assert client.get(f'/api/v1/operations/{operation_id}').json()['state'] == 'succeeded'
    original = put(client, old, key=key).json()
    assert original['work']['collection']['status'] == 'watching'
    fake.write_failure = None
    assert put(client, work(client), 'completed').status_code == 200
    assert put(client, old, key=key).json() == original
    assert client.get(f'/api/v1/operations/{operation_id}').json()['work'] == original['work']
    assert len(fake.writes) == 2


@pytest.mark.parametrize('stall,expected', [('first_read', 200), ('preflight', 502), ('readback', 202)])
def test_collection_foreground_budget_recovers_or_returns_without_replaying(app, caplog, stall, expected):
    application, client, fake = app
    fake.rows[101] = collection(101, 3)
    sync(app)
    old = work(client)
    key = str(uuid4())
    clock = 0.0
    reads = []
    writes = []
    allow_readback = False

    def advance(seconds):
        nonlocal clock
        clock += seconds

    def handler(request):
        if request.url.path == '/v0/me':
            advance(0.4)
            return httpx.Response(200, json={'id': 7, 'username': 'fixture'})
        if request.method == 'PATCH':
            assert request.content == b'{"type":2}'
            advance(0.6)
            writes.append(request)
            return httpx.Response(204)
        timeout = request.extensions['timeout']['read']
        reads.append(timeout)
        if stall == 'preflight' or (stall == 'first_read' and len(reads) == 1) or (
                stall == 'readback' and writes and not allow_readback):
            advance(timeout)
            raise httpx.ReadTimeout('synthetic stall')
        advance(0.4)
        return httpx.Response(200, json=collection(101, 2 if writes else 3))

    service = application.state.collections
    service.provider = make(handler, clock=lambda: clock, sleep=advance)
    try:
        with caplog.at_level('INFO', logger='uvicorn.error'):
            response = put(client, old, 'completed', key)
        assert response.status_code == expected
        assert reads[0] == 4.0
        assert clock <= 12
        assert 'transport_error=ReadTimeout' in caplog.text
        assert 'endpoint=identity method=GET' in caplog.text
        assert 'synthetic-secret' not in caplog.text
        assert '/v0/users/fixture/' not in caplog.text
        if expected == 200:
            assert clock == pytest.approx(6.05)
        else:
            assert clock == pytest.approx(12)
            assert work(client)['collection']['status'] == 'watching'
        if expected == 202:
            allow_readback = True
            operation_id = response.json()['id']
            settled = client.post(f'/api/v1/operations/{operation_id}/confirm-collection')
            assert settled.json()['state'] == 'succeeded'
            assert settled.json()['work']['collection']['status'] == 'completed'
        final = put(client, old, 'completed', key)
        assert final.status_code == (502 if expected == 502 else 200)
        assert len(writes) == (0 if expected == 502 else 1)
        with service.database.sessions() as session:
            records = list(session.scalars(select(WatchRecord).where(
                WatchRecord.work_id == old['id'], WatchRecord.kind == 'work_completed')))
        assert len(records) == len(writes)
    finally:
        service.provider.close()
        service.provider = fake


def test_definite_rejection_no_retry_and_conservative_existing_404(app):
    _, client, fake = app
    sync(app)
    old = work(client)
    fake.write_failure = 'reject'
    key = str(uuid4())
    result = put(client, old, key=key)
    assert result.status_code == 503
    assert put(client, old, key=key).status_code == 503
    assert work(client)['collection']['status'] == 'wish'
    assert len(fake.writes) == 1
    fake.rows.clear()
    assert put(client, old).json()['error']['code'] == 'COLLECTION_UNREADABLE'
    assert len(fake.writes) == 1


def test_identity_change_never_overwrites_or_writes(app):
    application, client, fake = app
    sync(app)
    old = work(client)
    fake.identity = 99
    fake.rows.clear()
    assert sync(app)['error']['code'] == 'IDENTITY_CHANGED'
    assert put(client, old).json()['error']['code'] == 'IDENTITY_CHANGED'
    assert work(client)['collection']['status'] == 'wish'
    assert not fake.writes
    assert client.get('/api/v1/preferences').status_code == 200


def test_foreground_writes_finish_during_scan_and_stale_pages_are_discarded(app, monkeypatch):
    application, client, fake = app
    sync(app)
    old = work(client)
    searched = client.get('/api/v1/search', params={'q': 'fixture'}).json()['items'][0]
    captured, release = threading.Event(), threading.Event()
    scan = fake.collections
    pages = []

    def delayed_page(username, offset):
        page = scan(username, offset)
        pages.append(page)
        if len(pages) == 1:
            captured.set()
            assert release.wait(5)
        return page

    monkeypatch.setattr(fake, 'collections', delayed_page)
    try:
        one = client.post('/api/v1/sync/bangumi', json={}).json()
        assert captured.wait(2)
        two = client.post('/api/v1/sync/bangumi', json={}).json()
        assert one['id'] == two['id']
        assert put(client, searched, 'wish').status_code == 200
        changed = put(client, old, 'watching').json()['work']
    finally:
        release.set()
    application.state.collections.executor.submit(lambda: None).result(5)
    assert client.get(f"/api/v1/operations/{one['id']}").json()['state'] == 'succeeded'
    assert len(pages) == 2 and len(fake.writes) == 2
    assert work(client)['collection'] == changed['collection']
    with application.state.database.sessions() as session:
        assert session.get(CollectionSnapshot, searched['id']).missing_runs == 0


def test_list_pagination_filter_recommendations_and_validation(app):
    _, client, fake = app
    fake.rows = {n: collection(n, 1) for n in range(1, 52)}
    sync(app)
    listed = client.get('/api/v1/collections?status=wish&limit=24&offset=24').json()
    assert listed['total'] == 51 and len(listed['items']) == 24
    assert client.get('/api/v1/collections?status=wish&media=absent').json()['total'] == 0
    ids = set()
    for _ in range(12):
        samples = client.get('/api/v1/recommendations').json()['items']
        assert len(samples) == 3 and len({x['id'] for x in samples}) == 3
        ids.update(x['id'] for x in samples)
    assert ids - {x['id'] for x in listed['items']}
    for path in ['/collections?status=bad', '/search?q=x&limit=51', '/works/by-bangumi/0', '/search?q=%20%20']:
        assert client.get('/api/v1' + path).status_code == 422
    old = work(client, 1)
    assert client.put(f"/api/v1/works/{old['id']}/collection", json={'status': 'wish', 'expected_revision': 1}).status_code == 422
    assert not fake.writes


def test_restart_marks_inflight_uncertain_and_read_confirms_without_replay(app):
    application, client, fake = app
    sync(app)
    old = work(client)
    key = str(uuid4())
    fake.write_failure = 'lost'
    assert put(client, old, key=key).status_code == 202
    # Simulate a process dying after send while the durable operation was running.
    with application.state.database.sessions() as session:
        operation = session.scalar(select(Operation).where(Operation.request_key == key))
        operation.state = 'running'
        session.commit()
    fake.unreadable = False
    restarted = create_app(settings=application.state.settings, bangumi=fake)
    with TestClient(restarted, headers={'Authorization': f'Bearer {application.state.settings.agent_token}'}) as other:
        assert other.get(f'/api/v1/operations/by-request-key/{key}').json()['state'] == 'uncertain'
        assert not restarted.state.collections.confirm_attempts
        restarted.state.collections.confirm_pending(automatic=False)
        assert other.get(f'/api/v1/operations/by-request-key/{key}').json()['state'] == 'succeeded'
        assert len(fake.writes) == 1


def test_target_already_reached_confirms_once_without_upstream_mutation(app):
    _, client, fake = app
    sync(app)
    old = work(client)
    key = str(uuid4())
    result = put(client, old, 'wish', key)
    assert result.status_code == 200
    assert result.json()['work']['collection']['revision'] == old['collection']['revision'] + 1
    assert put(client, old, 'wish', key).json() == result.json()
    assert fake.writes == []


def test_confirmation_other_state_fails_and_preserves_remote_truth(app):
    application, client, fake = app
    sync(app)
    old = work(client)
    fake.write_failure = 'lost'
    result = put(client, old)
    assert result.status_code == 202
    fake.unreadable = False
    fake.rows[101]['type'] = 5
    application.state.collections.confirm_pending(automatic=False)
    operation = client.get(f"/api/v1/operations/{result.json()['id']}").json()
    assert operation['state'] == 'failed'
    assert work(client)['collection']['status'] == 'dropped'
    assert len(fake.writes) == 1



def test_new_routes_retain_auth_and_csrf_boundaries(app):
    application, client, _ = app
    settings = application.state.settings
    unauth = TestClient(application)
    for method, path, body in [
        ('GET', '/api/v1/collections?status=wish', None),
        ('GET', '/api/v1/search?q=fixture', None),
        ('GET', '/api/v1/works/by-bangumi/101', None),
        ('GET', '/api/v1/recommendations', None),
        ('POST', '/api/v1/sync/bangumi', {}),
    ]:
        assert unauth.request(method, path, json=body).status_code == 401
    login = unauth.post('/api/v1/auth/login', headers={'Origin': settings.public_origin}, json={'username': 'admin', 'password': 'synthetic'})
    assert login.status_code == 200
    assert unauth.post('/api/v1/sync/bangumi', json={}, headers={'Origin': settings.public_origin}).status_code == 403
    assert unauth.post('/api/v1/sync/bangumi', json={}, headers={'Origin': 'https://evil.example', 'X-CSRF-Token': login.json()['csrf_token']}).status_code == 403
    schema = client.get('/api/v1/openapi.json').json()
    for path in ['/api/v1/collections', '/api/v1/search', '/api/v1/sync/bangumi', '/api/v1/works/{work_id}/collection']:
        for operation in schema['paths'][path].values():
            assert operation['security']
    assert 'synthetic' not in __import__('json').dumps(schema)


def test_uncertain_absent_settles_only_after_new_complete_scan(app):
    application, client, fake = app
    sync(app)
    value = work(client, 999)
    fake.write_failure = 'lost'
    result = put(client, value, 'wish')
    assert result.status_code == 202
    fake.unreadable = False
    fake.rows.pop(999)
    application.state.collections.confirm_pending(automatic=False)
    assert client.get(f"/api/v1/operations/{result.json()['id']}").json()['state'] == 'uncertain'
    sync(app)
    assert client.get(f"/api/v1/operations/{result.json()['id']}").json()['state'] == 'failed'
    assert len(fake.writes) == 1


def test_result_persistence_interruption_is_read_confirmed_never_replayed(app, monkeypatch):
    application, client, fake = app
    sync(app)
    service = application.state.collections
    original = service.watching.finish
    failed = False
    def fail_once(*args, **kwargs):
        nonlocal failed
        if not failed:
            failed = True
            raise RuntimeError('synthetic persistence failure')
        return original(*args, **kwargs)
    monkeypatch.setattr(service.watching, 'finish', fail_once)
    response = put(client, work(client))
    assert response.status_code == 202
    assert response.json()['state'] == 'uncertain'
    service.confirm_pending(automatic=False)
    assert client.get(f"/api/v1/operations/{response.json()['id']}").json()['state'] == 'succeeded'
    assert len(fake.writes) == 1


def test_changed_credentials_require_new_scan_without_hiding_cached_library(app):
    application, client, fake = app
    sync(app)
    changed = replace(application.state.settings, bangumi_token='another-synthetic-token')
    other = create_app(settings=changed, bangumi=fake)
    with TestClient(other, headers={'Authorization': f'Bearer {changed.agent_token}'}) as second:
        assert second.get('/api/v1/integrations').json()[0]['error_code'] == 'SYNC_REQUIRED'
        assert second.get('/api/v1/collections?status=wish').json()['total'] == 1
        assert put(second, work(second)).json()['error']['code'] == 'SYNC_REQUIRED'
        assert len(fake.writes) == 0


def test_automatic_confirmation_budget_is_shared_with_automatic_scans(app, monkeypatch):
    application, client, fake = app
    sync(app)
    fake.write_failure = 'lost'
    result = put(client, work(client))
    key = result.json()['id']
    service = application.state.collections
    reads = 0
    original = fake.collection
    def counted(*args, **kwargs):
        nonlocal reads
        reads += 1
        return original(*args, **kwargs)
    monkeypatch.setattr(fake, 'collection', counted)
    for _ in range(7):
        service.confirm_due[key] = 0
        service.confirm_pending(automatic=True)
    assert reads == 3
    service.enqueue_sync(manual=False)
    service.executor.submit(lambda: None).result(5)
    assert reads == 3
    fake.unreadable = False
    service.confirm_pending(automatic=False)
    assert reads == 4
    assert client.get(f'/api/v1/operations/{key}').json()['state'] == 'succeeded'


def test_search_summary_does_not_prevent_full_bangumi_detail_fetch(app):
    application, client, fake = app
    fake.search = lambda q, limit, offset: SearchPage(total=1, limit=limit, offset=offset,
        data=[Subject.model_validate(slim(999) | {'short_summary': '搜索摘要'})])
    calls = []
    original = fake.subject
    def subject(subject_id):
        calls.append(subject_id)
        return original(subject_id)
    fake.subject = subject
    response = client.get('/api/v1/search?q=fixture')
    assert response.status_code == 200
    key = response.json()['items'][0]['id']
    detail = client.get('/api/v1/works/' + key)
    assert detail.status_code == 200
    assert detail.json()['summary'] == '完整简介'
    assert calls == [999]


@pytest.mark.parametrize('visible, expected_http', [(True, 200), (False, 202)])
def test_search_add_reads_back_immediately_after_empty_accepted(app, visible, expected_http):
    """Bangumi's create handler returns an empty 202 even after persisting the wish."""
    import httpx
    from test_bangumi_provider import make

    application, client, _ = app
    sync(app)
    searched = client.get('/api/v1/search', params={'q': 'fixture'}).json()['items'][0]
    calls = []

    def handle(request):
        calls.append((request.method, request.url.path))
        if request.url.path == '/v0/me':
            return httpx.Response(200, json={'id': 7, 'username': 'fixture'})
        if request.method == 'POST':
            import json
            assert json.loads(request.content) == {'type': 1}
            return httpx.Response(202)
        if visible and len(calls) == 4:
            return httpx.Response(200, json=collection(999, 1))
        return httpx.Response(404)

    application.state.collections.provider = make(handle)
    response = put(client, searched, 'wish')
    assert calls == [('GET', '/v0/me'), ('GET', '/v0/users/fixture/collections/999'),
                     ('POST', '/v0/users/-/collections/999'), ('GET', '/v0/users/fixture/collections/999')]
    assert response.status_code == expected_http
    assert response.json()['work']['collection']['status'] == ('wish' if visible else None)


def test_manual_collection_check_reads_only_selected_work_and_never_replays(app):
    _, client, fake = app
    sync(app)
    writes = []
    for subject in (999, 1000):
        fake.unreadable = False
        fake.write_failure = 'lost'
        response = put(client, work(client, subject), 'wish')
        assert response.status_code == 202
        writes.append(response.json()['id'])

    fake.unreadable = False
    path = f'/api/v1/operations/{writes[0]}/confirm-collection'
    # A full scan would fail the test, even if it eventually confirmed the work.
    fake.collections = lambda *_: pytest.fail('unexpected full scan')
    first = client.post(path)
    assert first.json()['state'] == 'succeeded'
    assert first.json()['work']['collection']['status'] == 'wish'
    assert client.get(f'/api/v1/operations/{writes[1]}').json()['state'] == 'uncertain'
    fake.me = lambda **_: pytest.fail('terminal result should be local')
    assert client.post(path).json() == first.json()
    assert len(fake.writes) == 2


def test_collection_sort_before_pagination_uses_display_name_site_score_and_stable_ties(app):
    _, client, fake = app
    fake.rows = {n: collection(n, 1) for n in (103, 101, 104, 102)}
    for n, updated in [(103, '2026-01-09T00:00:00+08:00'), (101, '2026-01-08T16:00:00Z'),
                       (104, None), (102, '2026-01-08T06:00:00Z')]:
        fake.rows[n]['updated_at'] = updated
    for row, score, title in [(103, 9, 'Beta'), (101, 9, 'beta'), (104, 0, 'Gamma'), (102, 6, '')]:
        fake.rows[row]['subject'].update(score=score, name='Alpha', name_cn=title)
    assert sync(app)['state'] == 'succeeded'

    def ids(sort, offset):
        response = client.get('/api/v1/collections', params=dict(status='wish', sort=sort, limit=2, offset=offset))
        assert response.status_code == 200
        assert response.json()['total'] == 4
        return [item['bangumi_subject_id'] for item in response.json()['items']]

    for sort, expected in [('score_desc', [101, 103, 102, 104]), ('score_asc', [102, 101, 103, 104]),
                           ('updated_desc', [101, 103, 102, 104]), ('updated_asc', [102, 101, 103, 104]),
                           ('name_asc', [102, 101, 103, 104]), ('name_desc', [104, 101, 103, 102])]:
        assert ids(sort, 0) + ids(sort, 2) == expected
    assert client.get('/api/v1/collections?status=wish&sort=invalid').status_code == 422
    assert not fake.writes
