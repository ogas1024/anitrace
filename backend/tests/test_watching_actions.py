"""W03-W07: actual authenticated application with synthetic official HTTP."""
import copy
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from uuid import uuid4

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import func, select

from app.db.models import (CollectionSnapshot, EpisodeSnapshot, Operation, ProviderState,
                          WatchIntent, WatchRecord, WatchRun, Work)
from app.main import create_app
from app.providers.bangumi import Bangumi
from app.services.lifecycle import recover_startup
from app.services.portability import export_database, import_document
from app.services.resources import utc_now
from test_history import history, write, wt


class Upstream:
    def __init__(self, subject):
        self.subject, self.status, self.identity = subject, 2, 7
        self.episodes = [self.chapter(ep, kind, order, state) for ep, kind, order, state in
                         ((101,0,1,2),(102,0,8.5,0),(103,1,1,1))]
        self.requests = []
        self.failure, self.bad_page = None, None
        self.unreadable = self.partial = self.side_effect = self.read_failure = False
        self.page_size = 100

    @staticmethod
    def chapter(ep, kind, order, state):
        return {'episode': {'id':ep,'type':kind,'sort':order,'name':f'Episode {ep}','name_cn':''},
                'type':state,'updated_at':0}

    @property
    def writes(self):
        return [r for r in self.requests if r.method != 'GET']

    def __call__(self, request):
        self.requests.append(request)
        path = request.url.path
        if self.unreadable:
            raise httpx.ReadTimeout('synthetic unavailable')
        if path == '/v0/me':
            return httpx.Response(200,json={'id':self.identity,'username':'fixture'})
        if request.method != 'GET':
            if self.failure == 'reject':
                return httpx.Response(403)
            data = json.loads(request.content)
            if path.endswith(f'/collections/{self.subject}'):
                assert set(data) == {'type'}
                self.status = data['type']
            else:
                ids = data['episode_id'] if 'episode_id' in data else [int(path.rsplit('/',1)[-1])]
                if self.partial: ids = ids[:1]
                for row in self.episodes:
                    if row['episode']['id'] in ids: row['type'] = data['type']
                if self.side_effect: self.status = 2
            if self.failure == 'lost':
                self.unreadable = True
                raise httpx.ReadTimeout('synthetic lost response')
            return httpx.Response(204)
        if path.endswith(f'/collections/{self.subject}'):
            return httpx.Response(404) if self.status is None else httpx.Response(200,json={
                'subject_id':self.subject,'subject_type':2,'type':self.status})
        if path.startswith('/v0/users/-/collections/-/episodes/'):
            if self.read_failure:
                return httpx.Response(502)
            ep = int(path.rsplit('/', 1)[-1])
            for row in self.episodes:
                if row['episode']['id'] == ep:
                    return httpx.Response(200, json=row | {'episode': {'subject_id': self.subject} | row['episode']})
            return httpx.Response(404)
        if path == '/v0/episodes' or path.endswith('/episodes'):
            if self.read_failure: return httpx.Response(502)
            offset = int(request.url.params.get('offset',0))
            rows = copy.deepcopy(self.episodes[offset:offset+self.page_size])
            if self.bad_page == 'duplicate' and offset and rows: rows[0] = copy.deepcopy(self.episodes[0])
            if self.bad_page == 'empty' and offset: rows = []
            if self.bad_page == 'enum' and rows: rows[0]['type'] = 9
            if self.bad_page == 'wrong_subject' and rows: rows[0]['episode']['subject_id'] = self.subject+1
            if path == '/v0/episodes': rows = [row['episode'] for row in rows]
            return httpx.Response(200,json={'data':rows,'limit':100,
                'offset':offset+(1 if self.bad_page=='offset' else 0),
                'total':len(self.episodes)+(1 if self.bad_page=='total' and offset else 0)})
        raise AssertionError((request.method,path))


@pytest.fixture
def watching(history):
    app,client,work_id,_ = history
    with app.state.database.sessions.begin() as session:
        subject = session.get(Work,work_id).bangumi_subject_id
        snap = session.get(CollectionSnapshot,work_id)
        snap.present, snap.status = True, 'completed'
        state = session.get(ProviderState,'bangumi')
        state.identity, state.last_success_at = '7',utc_now()
        state.config_fingerprint = app.state.collections.fingerprint
    upstream = Upstream(subject)
    app.state.collections.provider = Bangumi('synthetic','fixture/AniTrace/0.1',
        transport=httpx.MockTransport(upstream),sleep=lambda _:None)
    yield app,client,work_id,upstream


def action(client, work_id, kind, *, run=None, key=None, revision=None):
    collection = client.get(f'/api/v1/works/{work_id}').json()['collection']
    return write(client,'POST',f'/works/{work_id}/watch-actions',{
        'action':kind,'watch_time':wt(),'run_id':run['id'] if run else None,
        'expected_revision':run['revision'] if run else None,
        'expected_collection_revision':collection['revision'] if revision is None else revision},key)


def chapters(client, work_id, **params):
    return client.get(f'/api/v1/works/{work_id}/episodes',params=params)


def set_chapters(client, work_id, ids, *, status='completed', revision=None, key=None):
    if revision is None: revision = chapters(client,work_id).json()['episode_revision']
    return write(client,'PUT',f'/works/{work_id}/episode-collection',{
        'episode_ids':ids,'status':status,'expected_episode_revision':revision},key)


def operation(client, response):
    body = response.json()
    key = body.get('operation_id') or body.get('remote_operation_id') or body.get('id') or body['error']['operation_id']
    return client.get(f'/api/v1/operations/{key}').json()


def complete_through(client, work_id, episode_id, *, run=None, sync=True, key=None, revision=0, episode_revision=None, watch_time=None):
    if episode_revision is None:
        episode_revision = chapters(client, work_id).json()['episode_revision']
    return write(client, 'PUT', f'/works/{work_id}/resume-point', {
        'run_id': run['id'] if run else None, 'episode_id': episode_id, 'position_seconds': None,
        'expected_revision': revision, 'complete_through': True, 'sync_episode': sync,
        'expected_episode_revision': episode_revision, **({'watch_time': watch_time} if watch_time is not None else {})}, key)


@pytest.mark.parametrize('sync', [False, True])
def test_cumulative_batch_uses_selected_time_and_preserves_prior_dates(watching, sync):
    app, client, work_id, up = watching
    up.episodes = [up.chapter(500 + number, 0, number, 0) for number in range(1, 6)]
    run = action(client, work_id, 'rewatch').json()['run']
    chapters(client, work_id)
    first_time = wt('day', '2026-10-20')
    assert write(client, 'POST', f'/works/{work_id}/watch-records', {
        'kind': 'episode_completed', 'run_id': run['id'], 'episode_id': 501, 'watch_time': first_time}).status_code == 201
    fifth_time = wt('exact', '2026-10-29T20:30:00+08:00')
    result = complete_through(client, work_id, 505, run=run, sync=sync, watch_time=fifth_time)
    assert result.status_code == 201, result.text
    if sync:
        assert operation(client, result)['state'] == 'succeeded'
    known = client.get('/api/v1/timeline', params={'work_id': work_id}).json()['items']
    dated_episodes = {row['episode_id']: row for row in known if row['kind'] == 'episode_completed'}
    assert set(dated_episodes) == {501, 502, 503, 504, 505}
    assert dated_episodes[501]['watch_time'] == first_time
    assert all(dated_episodes[ep]['watch_time'] == wt('exact', '2026-10-29T12:30:00Z') for ep in (502, 503, 504, 505))
    unknown = client.get('/api/v1/timeline', params={'work_id': work_id, 'time': 'unknown'}).json()['items']
    assert not [row for row in unknown if row.get('kind') == 'episode_completed']
    assert client.get(f'/api/v1/works/{work_id}/watching').json()['current_run']['id'] == run['id']
    assert up.status == 3


def test_cumulative_batch_enriches_unknown_once_and_preserves_known_time(watching):
    app, client, work_id, up = watching
    assert complete_through(client, work_id, 102, sync=False).status_code == 201
    with app.state.database.sessions() as session:
        original = session.scalar(select(WatchRecord).where(WatchRecord.episode_id == 102))
        identity = original.id
    key = str(uuid4())
    value = wt('day', '2026-10-29')
    result = complete_through(client, work_id, 102, sync=False, revision=1, watch_time=value, key=key)
    assert result.status_code == 200, result.text
    assert complete_through(client, work_id, 102, sync=False, revision=1, watch_time=value, key=key).json() == result.json()
    assert complete_through(client, work_id, 102, sync=False, revision=1, watch_time=wt('day', '2026-10-30'), key=key).status_code == 409
    assert complete_through(client, work_id, 102, sync=False, revision=2, watch_time=wt('day', '2026-10-30')).status_code == 200
    with app.state.database.sessions() as session:
        rows = list(session.scalars(select(WatchRecord).where(WatchRecord.kind == 'episode_completed')))
        assert len(rows) == 2
        target = next(row for row in rows if row.episode_id == 102)
        assert target.id == identity and target.revision == 2 and target.watch_time == value
        assert next(row for row in rows if row.episode_id == 101).watch_time == value
        assert all(row.revision == 2 for row in rows)


@pytest.mark.parametrize('failure', [None, 'lost'])
def test_dated_cumulative_export_restore_and_same_key_replay(watching, tmp_path, failure):
    from app.config import Settings
    from app.services.portability import PortabilityError, validate_document
    app, client, work_id, up = watching
    up.failure = failure
    key, value = str(uuid4()), wt('day', '2026-10-29')
    revision = chapters(client, work_id).json()['episode_revision']
    result = complete_through(client, work_id, 102, watch_time=value, key=key, episode_revision=revision)
    assert result.status_code == 201, result.text
    writes = len(up.writes)
    document = export_database(app.state.database.path)
    invalid = copy.deepcopy(document)
    invalid['history']['intents'][0]['payload']['completion_watch_time'] = wt('day', '2026-10-30')
    with pytest.raises(PortabilityError):
        validate_document(invalid)
    target = tmp_path / 'dated-cumulative.sqlite3'
    import_document(document, target)
    restored = export_database(target)
    assert restored['history']['records'] == document['history']['records']
    restored_app = create_app(settings=Settings(data_dir=tmp_path, public_origin='https://test.example',
        admin_username='admin', password_hash='fixture', agent_token='a' * 48, auto_sync=False), database_path=target)
    with TestClient(restored_app, base_url='https://test.example', headers={'Authorization': 'Bearer ' + 'a' * 48}) as restored_client:
        replay = complete_through(restored_client, work_id, 102, watch_time=value, key=key, episode_revision=revision)
        assert replay.json() == result.json()
    assert len(up.writes) == writes


def test_bookmark_rejects_completion_time_and_openapi_exposes_it(watching):
    _, client, work_id, _ = watching
    chapters(client, work_id)
    assert write(client, 'PUT', f'/works/{work_id}/resume-point', {
        'run_id': None, 'episode_id': 102, 'position_seconds': None, 'expected_revision': 0,
        'watch_time': wt()}).status_code == 422
    schema = client.get('/api/v1/openapi.json').json()['components']['schemas']['ResumeInput']
    assert 'watch_time' in schema['properties']


def test_cumulative_completion_uses_all_actual_chapters_and_preserves_dates(watching):
    app, client, work_id, up = watching
    up.episodes += [up.chapter(105, 0, 2, 3), up.chapter(106, 0, 4, 0), up.chapter(107, 0, 9, 0)]
    up.page_size = 2
    run = action(client, work_id, 'rewatch').json()['run']
    page = chapters(client, work_id, limit=1).json()
    assert len(page['items']) == 1 and page['total'] == 6
    known = write(client, 'POST', f'/works/{work_id}/watch-records', {
        'kind': 'episode_completed', 'episode_id': 105, 'run_id': run['id'], 'watch_time': wt()}).json()['record']
    key = str(uuid4())
    result = complete_through(client, work_id, 102, run=run, key=key, episode_revision=page['episode_revision'])
    assert result.status_code == 201, result.text
    assert operation(client, result)['state'] == 'succeeded'
    current = chapters(client, work_id).json()['items']
    assert {ep['episode_id'] for ep in current if ep['run_completed']} == {101, 105, 106, 102}
    assert {ep['episode_id'] for ep in current if ep['episode_status'] == 'completed'} == {101, 105, 106, 102}
    assert next(ep for ep in current if ep['episode_id'] == 103)['episode_status'] == 'wish'
    with app.state.database.sessions() as session:
        rows = list(session.scalars(select(WatchRecord).where(WatchRecord.kind == 'episode_completed')))
        assert len(rows) == 4
        assert next(r for r in rows if r.id == known['id']).watch_time == wt()
        assert all(r.watch_time == {'precision': 'unknown'} for r in rows if r.id != known['id'])
    before = len(up.writes)
    replay = complete_through(client, work_id, 102, run=run, key=key, episode_revision=page['episode_revision'])
    assert replay.json() == result.json() and len(up.writes) == before
    # Moving the anchor backwards never clears later completions or duplicates facts.
    assert complete_through(client, work_id, 105, run=run, revision=1).status_code == 200
    assert client.get(f'/api/v1/works/{work_id}/watching').json()['run_progress'] == [
        {'run_id': run['id'], 'completed_episode_count': 4}]
    assert up.status == 3  # No implicit whole-work completion.


def test_cumulative_completion_is_local_first_and_specials_have_separate_scope(watching):
    app, client, work_id, up = watching
    up.episodes += [up.chapter(105, 1, 2, 0), up.chapter(106, 1, 3, 0)]
    revision = chapters(client, work_id).json()['episode_revision']
    app.state.collections.provider = None
    before = len(up.requests)
    result = complete_through(client, work_id, 105, sync=False, episode_revision=revision)
    assert result.status_code == 201 and result.json()['remote_operation_id'] is None
    assert len(up.requests) == before
    episodes = chapters(client, work_id).json()['items']
    assert {ep['episode_id'] for ep in episodes if ep['run_completed']} == {103, 105}
    assert client.get(f'/api/v1/works/{work_id}/watching').json()['current_run'] is None
    assert client.get('/api/v1/timeline').json()['total'] == 0
    result = complete_through(client, work_id, 102, revision=1, episode_revision=revision)
    assert result.status_code == 200 and result.json()['remote_error'] == 'NOT_CONFIGURED'
    assert operation(client, result)['local_result'] == 'saved'
    with app.state.database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(WatchRecord)) == 4


def test_cumulative_completion_revision_conflicts_are_atomic(watching):
    app, client, work_id, up = watching
    revision = chapters(client, work_id).json()['episode_revision']
    result = complete_through(client, work_id, 102, episode_revision=revision + 1)
    assert result.status_code == 409
    with app.state.database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(WatchRecord)) == 0
    assert not up.writes
    result = complete_through(client, work_id, 102, episode_revision=revision, revision=1)
    assert result.status_code == 409
    assert not up.writes


def test_cumulative_completion_lost_response_keeps_facts_and_recovers_readonly(watching, tmp_path):
    app, client, work_id, up = watching
    run = action(client, work_id, 'rewatch').json()['run']
    revision = chapters(client, work_id).json()['episode_revision']
    up.failure = 'lost'
    result = complete_through(client, work_id, 102, run=run, episode_revision=revision)
    assert result.status_code == 201 and operation(client, result)['state'] == 'uncertain'
    writes = len(up.writes)
    up.failure, up.unreadable = None, False
    app.state.collections.confirm_pending(automatic=False)
    assert operation(client, result)['state'] == 'succeeded' and len(up.writes) == writes
    document = export_database(app.state.database.path)
    imported = tmp_path / 'cumulative-import.sqlite3'
    import_document(document, imported)
    restored = export_database(imported)
    assert restored['history']['records'] == document['history']['records']
    assert restored['history']['resume_points'] == document['history']['resume_points']
    assert len(restored['history']['records']) == 3  # start + two unknown-date completions


def test_cumulative_completion_crosses_ui_and_transport_pages(watching, tmp_path):
    app, client, work_id, up = watching
    up.episodes = [up.chapter(1000 + i, 0, i, 0) for i in range(1, 152)]
    page = chapters(client, work_id, limit=100).json()
    result = complete_through(client, work_id, 1151, episode_revision=page['episode_revision'])
    assert result.status_code == 201, result.text
    assert operation(client, result)['state'] == 'succeeded'
    assert [len(json.loads(req.content)['episode_id']) for req in up.writes] == [100, 51]
    assert len(operation(client, result)['episode_results']) == 151
    with app.state.database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(WatchRecord)) == 151
    import_document(export_database(app.state.database.path), tmp_path / 'many-chapters.sqlite3')


@pytest.mark.parametrize('after,failure,confirmed', [(0, 'lost', 100), (1, 'reject', 100), (1, 'lost', 151)])
def test_cumulative_batch_failure_never_dispatches_remaining_or_retries(watching, after, failure, confirmed):
    app, client, work_id, up = watching
    up.episodes = [up.chapter(1000 + i, 0, i, 0) for i in range(1, 152)]
    revision = chapters(client, work_id).json()['episode_revision']
    def fail_selected_batch(request):
        if request.method != 'GET' and len(up.writes) == after:
            up.failure = failure
        return up(request)
    app.state.collections.provider = Bangumi('synthetic', 'fixture/AniTrace/0.1',
        transport=httpx.MockTransport(fail_selected_batch), sleep=lambda _: None)
    result = complete_through(client, work_id, 1151, episode_revision=revision)
    assert result.status_code == 201 and operation(client, result)['state'] == 'uncertain'
    count = len(up.writes)
    assert count == after + 1
    up.unreadable, up.failure = False, None
    app.state.collections.confirm_pending(automatic=False)
    op = operation(client, result)
    assert op['state'] == ('succeeded' if confirmed == 151 else 'failed')
    assert sum(row['state'] == 'confirmed' for row in op['episode_results']) == confirmed
    assert len(up.writes) == count
    with app.state.database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(WatchRecord)) == 151


def test_rewatch_pause_resume_finish_and_ordinary_status_are_distinct(watching):
    app,client,work_id,up = watching
    assert chapters(client,work_id).json()['items'][1]['sort'] == 8.5
    started = action(client,work_id,'rewatch')
    assert started.status_code == 200,started.text
    run = started.json()['run']
    assert run['state']=='active' and up.status==3
    assert [row['type'] for row in up.episodes]==[2,0,1]
    assert action(client,work_id,'rewatch').status_code==409
    unknown = client.get('/api/v1/timeline',params={'time':'unknown'}).json()
    assert unknown['total']==1 and unknown['items'][0]['item_type']=='baseline'
    paused = action(client,work_id,'pause',run=run)
    assert paused.status_code==200 and up.status==4
    resumed = action(client,work_id,'resume',run=paused.json()['run'])
    assert resumed.status_code==200 and resumed.json()['run']['id']==run['id'] and up.status==3
    finished = action(client,work_id,'finish',run=resumed.json()['run'])
    assert finished.status_code==200 and up.status==2 and finished.json()['run']['result']=='completed'
    assert action(client,work_id,'finish',run=finished.json()['run']).status_code==409
    assert [row['type'] for row in up.episodes]==[2,0,1] and len(up.writes)==4
    assert all(set(json.loads(req.content))=={'type'} for req in up.writes)
    before = client.get('/api/v1/timeline').json()['total']
    collection = client.get(f'/api/v1/works/{work_id}').json()['collection']
    assert write(client,'PUT',f'/works/{work_id}/collection',{
        'status':'watching','expected_revision':collection['revision']}).status_code==200
    summary = client.get(f'/api/v1/works/{work_id}/watching').json()
    # The canonical five-state API now records the item-level rewatch directly.
    assert summary['current_run']['id'] != run['id'] and summary['hint'] is None
    assert client.get('/api/v1/timeline').json()['total']==before+1
    assert export_database(app.state.database.path)['history']['intents']


@pytest.mark.parametrize('kind',['start','rewatch','finish'])
def test_rejection_preserves_correct_local_semantics(watching,kind):
    app,client,work_id,up = watching
    up.failure='reject'
    if kind=='finish':
        up.status=3
        with app.state.database.sessions.begin() as session:
            session.get(CollectionSnapshot,work_id).status='watching'
    result=action(client,work_id,kind)
    assert result.status_code==503,result.text
    op=operation(client,result)
    assert op['state']=='failed' and op['local_result']==('saved' if kind=='finish' else 'pending')
    assert client.get(f'/api/v1/works/{work_id}/watching').json()['current_run'] is None
    assert len(up.writes)==1
    with app.state.database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(WatchRecord))==(1 if kind=='finish' else 0)


def test_lost_response_same_key_restart_and_readonly_confirm_activate_once(watching):
    app,client,work_id,up=watching
    key=str(uuid4()); rev=client.get(f'/api/v1/works/{work_id}').json()['collection']['revision']
    up.failure='lost'
    result=action(client,work_id,'rewatch',key=key)
    assert result.status_code==202 and result.json()['run']['state']=='draft'
    assert operation(client,result)['local_result']=='pending'
    assert client.get(f'/api/v1/works/{work_id}/watching').json()['current_run'] is None
    assert action(client,work_id,'rewatch',key=key,revision=rev).status_code==202 and len(up.writes)==1
    recover_startup(app.state.database,app.state.settings)
    up.unreadable=False; up.failure=None
    app.state.collections.confirm_pending(automatic=False)
    op=operation(client,result)
    assert op['state']=='succeeded' and op['local_result']=='saved'
    replay=action(client,work_id,'rewatch',key=key,revision=rev)
    assert replay.status_code==200 and replay.json()['run']['id']==result.json()['run']['id']
    app.state.collections.confirm_pending(automatic=False)
    with app.state.database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(WatchRun))==1
        assert session.scalar(select(func.count()).select_from(WatchRecord))==1
    assert len(up.writes)==1


def test_success_then_local_interrupt_recovers_readonly(watching,monkeypatch):
    app,client,work_id,up=watching
    original=app.state.collections.watching.finish; broken=[True]
    def interrupted(*args,**kwargs):
        if broken[0] and kwargs.get('confirmed_collection'):
            broken[0]=False
            raise RuntimeError('synthetic local interruption')
        return original(*args,**kwargs)
    monkeypatch.setattr(app.state.collections.watching,'finish',interrupted)
    result=action(client,work_id,'rewatch')
    assert result.status_code==202 and up.status==3 and result.json()['run']['state']=='draft'
    app.state.collections.confirm_pending(automatic=False)
    assert operation(client,result)['state']=='succeeded' and len(up.writes)==1


def test_external_change_preflight_never_activates_or_overwrites(watching):
    app,client,work_id,up=watching
    up.status=1
    result=action(client,work_id,'rewatch')
    assert result.status_code==409 and result.json()['error']['code']=='STATE_CHANGED' and not up.writes
    assert client.get(f'/api/v1/works/{work_id}/watching').json()['current_run'] is None
    assert client.get(f'/api/v1/works/{work_id}').json()['collection']['status']=='wish'


def test_chapter_noop_single_batch_and_partial_results(watching):
    app,client,work_id,up=watching
    initial=chapters(client,work_id)
    assert initial.status_code==200,initial.text
    assert [row['episode_status'] for row in initial.json()['items']]==['completed','uncollected','wish']
    assert all(row['provider_updated_at'] is None for row in initial.json()['items'])
    unchanged=set_chapters(client,work_id,[101])
    assert unchanged.status_code==200 and operation(client,unchanged)['episode_results'][0]['state']=='unchanged'
    assert not up.writes
    single=set_chapters(client,work_id,[102])
    assert single.status_code==200 and up.writes[-1].method=='PUT'
    assert json.loads(up.writes[-1].content)=={'type':2}
    assert set_chapters(client,work_id,[102,103],status='wish').status_code==200
    batch=set_chapters(client,work_id,[102,103])
    assert batch.status_code==200 and up.writes[-1].method=='PATCH'
    assert json.loads(up.writes[-1].content)=={'episode_id':[102,103],'type':2}
    up.partial=True
    partial=set_chapters(client,work_id,[102,103],status='dropped')
    assert partial.status_code==409
    assert [r['state'] for r in operation(client,partial)['episode_results']]==['confirmed','failed']
    assert up.status==2 and client.get('/api/v1/timeline').json()['total']==0


@pytest.mark.parametrize('failure',['duplicate','empty','enum','wrong_subject','total','offset'])
def test_failed_chapter_scan_preserves_previous_snapshot(watching,failure):
    app,client,work_id,up=watching
    initial=chapters(client,work_id).json()
    up.page_size=1; up.bad_page=failure
    response=chapters(client,work_id,refresh=True)
    assert response.status_code==200,response.text
    value=response.json()
    assert value['items']==initial['items'] and value['episode_revision']==initial['episode_revision']
    assert value['stale'] and value['refresh_error']


def test_uncollected_unknown_cache_and_zero_timeline_network(watching):
    app,client,work_id,up=watching
    up.status=None
    with app.state.database.sessions.begin() as session:
        snap=session.get(CollectionSnapshot,work_id); snap.status,snap.present=None,False
    result=chapters(client,work_id).json()
    assert all(row['episode_status'] is None for row in result['items'])
    count=len(up.requests)
    for _ in range(3):
        assert chapters(client,work_id).status_code==200
        assert client.get('/api/v1/timeline').status_code==200
        assert client.get(f'/api/v1/works/{work_id}/watching').status_code==200
    assert len(up.requests)==count
    assert set_chapters(client,work_id,[101]).status_code==409 and not up.writes


def test_episode_side_effect_latches_and_never_corrects_five_state(watching):
    app,client,work_id,up=watching
    assert action(client,work_id,'rewatch').status_code==200
    up.side_effect=True
    result=set_chapters(client,work_id,[102])
    assert result.status_code==502 and result.json()['error']['code']=='EPISODE_SIDE_EFFECT'
    assert up.status==2 and client.get(f'/api/v1/works/{work_id}').json()['collection']['status']=='completed'
    summary=client.get(f'/api/v1/works/{work_id}/watching').json()
    assert summary['runs'][0]['result']=='unknown' and client.get('/api/v1/timeline').json()['total']==1
    recover_startup(app.state.database,app.state.settings)
    count=len(up.writes)
    assert set_chapters(client,work_id,[103]).status_code==502 and len(up.writes)==count
    with app.state.database.sessions() as session:
        assert session.get(ProviderState,'bangumi').episode_writes_blocked


def test_episode_lost_response_partial_results_readonly_recovery(watching):
    app,client,work_id,up=watching
    chapters(client,work_id)
    up.failure='lost'; up.partial=True
    result=set_chapters(client,work_id,[102,103])
    assert result.status_code==202
    assert [r['state'] for r in operation(client,result)['episode_results']]==['uncertain','uncertain']
    count=len(up.writes); up.unreadable=False; up.failure=None
    assert operation(client,result)['state']=='uncertain'
    recover_startup(app.state.database,app.state.settings)
    app.state.collections.confirm_pending(automatic=False)
    op=operation(client,result)
    assert op['state']=='failed' and [r['state'] for r in op['episode_results']]==['confirmed','failed']
    assert len(up.writes)==count


def test_record_sync_preserves_fact_on_rejection_or_stale_revision(watching):
    app,client,work_id,up=watching
    rev=chapters(client,work_id).json()['episode_revision']; up.failure='reject'
    payload={'kind':'episode_completed','watch_time':wt(),'episode_id':102,
             'sync_episode':True,'expected_episode_revision':rev}
    key=str(uuid4()); path=f'/works/{work_id}/watch-records'
    result=write(client,'POST',path,payload,key)
    assert result.status_code==201,result.text
    assert result.json()['local_result']=='saved' and result.json()['remote_error']=='PROVIDER_AUTH_FAILED'
    assert operation(client,result)['state']=='failed'
    assert write(client,'POST',path,payload,key).json()==result.json() and len(up.writes)==1
    up.failure=None
    result=write(client,'POST',path,payload|{'expected_episode_revision':999})
    assert result.status_code==201 and result.json()['remote_error']=='REVISION_CONFLICT'
    assert client.get('/api/v1/timeline').json()['total']==2
    assert export_database(app.state.database.path)['history']['mutations']


def test_local_episode_fact_needs_no_provider_and_opens_no_run(watching):
    app,client,work_id,up=watching
    app.state.collections.provider=None
    result=write(client,'POST',f'/works/{work_id}/watch-records',{
        'kind':'episode_completed','episode_id':101,'watch_time':wt()})
    assert result.status_code==201 and result.json()['remote_operation_id'] is None
    assert client.get(f'/api/v1/works/{work_id}/watching').json()['current_run'] is None and not up.requests


def test_concurrent_same_action_key_creates_one_run(watching):
    app,client,work_id,up=watching
    rev=client.get(f'/api/v1/works/{work_id}').json()['collection']['revision']; key=str(uuid4())
    with ThreadPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(lambda _:action(client,work_id,'rewatch',key=key,revision=rev),range(4)))
    assert {r.status_code for r in results}<={200,202,409}
    valid=[r for r in results if r.status_code in {200,202}]
    assert valid and len({r.json()['intent_id'] for r in valid})==1 and len(up.writes)==1
    assert action(client,work_id,'start',key=key,revision=rev).status_code==409
    assert action(client,work_id,'rewatch',revision=rev).status_code==409


def test_pending_intent_json_restore_preserves_key_and_never_replays(watching,tmp_path):
    app,client,work_id,up=watching
    rev=client.get(f'/api/v1/works/{work_id}').json()['collection']['revision']; key=str(uuid4())
    up.failure='lost'; pending=action(client,work_id,'rewatch',key=key)
    assert pending.status_code==202
    document=export_database(app.state.database.path)
    target=tmp_path/'import'; target.mkdir(); import_document(document,target/'anitrace.sqlite3')
    restored=create_app(settings=replace(app.state.settings,data_dir=target),bangumi=app.state.collections.provider)
    up.unreadable=False; up.failure=None
    with TestClient(restored,base_url=app.state.settings.public_origin,
                    headers={'Authorization':'Bearer '+app.state.settings.agent_token}) as new:
        assert operation(new,pending)['state']=='uncertain'
        restored.state.collections.confirm_pending(automatic=False)
        assert operation(new,pending)['state']=='succeeded'
        assert action(new,work_id,'rewatch',key=key,revision=rev).status_code==200
        assert new.get(f'/api/v1/works/{work_id}/watching').json()['total']==1 and len(up.writes)==1


def test_first_scan_failure_is_bounded_and_never_fake_empty(watching):
    app,client,work_id,up=watching
    up.page_size=1; up.episodes=[up.chapter(1000+i,0,i,0) for i in range(21)]
    assert chapters(client,work_id).status_code==502
    assert len([r for r in up.requests if r.url.path.endswith('/episodes')])==20
    with app.state.database.sessions() as session:
        assert session.get(EpisodeSnapshot,work_id) is None


def test_noop_action_has_no_remote_write_but_new_history_round(watching):
    app,client,work_id,up=watching
    up.status=3
    with app.state.database.sessions.begin() as session:
        session.get(CollectionSnapshot,work_id).status='watching'
    result=action(client,work_id,'start')
    assert result.status_code==200 and result.json()['run']['state']=='active' and not up.writes
    assert client.get('/api/v1/timeline').json()['total']==1
    abandoned=action(client,work_id,'abandon',run=result.json()['run'])
    assert abandoned.status_code==200 and abandoned.json()['run']['result']=='abandoned' and up.status==5
    assert client.get('/api/v1/timeline').json()['total']==2


def test_record_sync_not_configured_busy_and_same_key_concurrency(watching):
    app,client,work_id,up=watching
    rev=chapters(client,work_id).json()['episode_revision']
    payload={'kind':'episode_completed','watch_time':wt(),'episode_id':102,
             'sync_episode':True,'expected_episode_revision':rev}
    path=f'/works/{work_id}/watch-records'
    app.state.collections.lock.acquire()
    try:
        result=write(client,'POST',path,payload)
        assert result.status_code==201 and result.json()['remote_error']=='BUSY'
    finally:
        app.state.collections.lock.release()
    assert not up.writes
    key=str(uuid4())
    with ThreadPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(lambda _:write(client,'POST',path,payload,key),range(4)))
    assert {r.status_code for r in results}=={201}
    assert len({r.json()['record']['id'] for r in results})==1 and len(up.writes)==1
    assert client.get('/api/v1/timeline').json()['total']==2
    # A distinct record survives a missing provider independently of chapter sync.
    payload['expected_episode_revision']=chapters(client,work_id).json()['episode_revision']
    app.state.collections.provider=None
    new=write(client,'POST',path,payload)
    assert new.status_code==201 and new.json()['remote_error']=='NOT_CONFIGURED'
    assert client.get('/api/v1/timeline').json()['total']==3


def test_manual_resume_and_episode_run_completion_never_use_old_watched_marks(watching):
    app,client,work_id,up=watching
    run=action(client,work_id,'rewatch').json()['run']
    page=chapters(client,work_id).json()
    assert page['items'][0]['episode_status']=='completed' and not any(row['run_completed'] for row in page['items'])
    result=write(client,'PUT',f'/works/{work_id}/resume-point',{
        'run_id':run['id'],'episode_id':102,'position_seconds':None,'expected_revision':0})
    assert result.status_code==201
    assert client.get('/api/v1/timeline').json()['total']==1 # start only
    assert write(client,'POST',f'/works/{work_id}/watch-records',{
        'kind':'episode_completed','episode_id':102,'run_id':run['id'],'watch_time':wt()}).status_code==201
    page=chapters(client,work_id).json()
    assert [row['run_completed'] for row in page['items']]==[False,True,False]
    summary=client.get(f'/api/v1/works/{work_id}/watching').json()
    assert summary['current_run']['state']=='active' and up.status==3
    assert len(up.writes)==1 # only the explicit rewatch


@pytest.mark.parametrize('remote_type,expected',[ (1,'paused'),(4,'paused'),(2,'ended'),(5,'paused') ])
def test_website_status_observation_changes_lifecycle_without_dated_facts(watching,remote_type,expected):
    app,client,work_id,up=watching
    run=action(client,work_id,'rewatch').json()['run']
    from app.services.bangumi import apply_snapshot
    from app.providers.bangumi import STATES
    with app.state.database.sessions.begin() as session:
        apply_snapshot(session.get(CollectionSnapshot,work_id),STATES[remote_type])
    summary=client.get(f'/api/v1/works/{work_id}/watching').json()
    observed=summary['runs'][0]
    assert observed['id']==run['id'] and observed['state']==expected
    assert observed['result']==('unknown' if expected=='ended' else None)
    assert observed['end_time']=={'precision':'unknown'} and summary['hint']=='external_state'
    assert client.get('/api/v1/timeline').json()['total']==1


def test_episode_write_permissions_cooldown_identity_and_unknown_status(watching):
    app,client,work_id,up=watching
    rev=chapters(client,work_id).json()['episode_revision']
    up.identity=9
    rejected=set_chapters(client,work_id,[102],revision=rev)
    assert rejected.status_code==503 and rejected.json()['error']['code']=='IDENTITY_CHANGED' and not up.writes
    up.identity=7
    provider=app.state.collections.provider; provider.auth_failed=False
    provider.cooldown_until=provider.clock()+100
    limited=set_chapters(client,work_id,[102],revision=rev)
    assert limited.status_code==429 and int(limited.headers['Retry-After'])>0 and not up.writes
    provider.cooldown_until=0
    assert set_chapters(client,work_id,[999999],revision=rev).status_code==422
    assert set_chapters(client,work_id,[102],revision=999).status_code==409
    for ids in ([102,102],[True],list(range(1,102)),[]):
        assert set_chapters(client,work_id,ids,revision=rev).status_code==422
    with app.state.database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(WatchRecord))==0


def test_automatic_confirmation_three_attempt_budget_and_get_inert(watching):
    app,client,work_id,up=watching
    up.failure='lost'
    pending=action(client,work_id,'rewatch'); key=pending.json()['intent_id']
    for _ in range(10):
        assert operation(client,pending)['state']=='uncertain'
    # Transport remains unavailable; force due time only to count the three allowed cycles.
    for _ in range(5):
        app.state.collections.confirm_due[key]=0
        app.state.collections.confirm_pending(automatic=True)
    assert app.state.collections.confirm_attempts[key]==3 and len(up.writes)==1
    count=len(up.requests)
    app.state.collections.confirm_pending(automatic=True)
    assert len(up.requests)==count


def test_cache_coalesces_parallel_reads_and_background_budget_has_no_old_completed_scan(watching):
    app,client,work_id,up=watching
    with ThreadPoolExecutor(max_workers=4) as pool:
        responses=list(pool.map(lambda _:chapters(client,work_id),range(4)))
    assert {r.status_code for r in responses}=={200}
    assert len([r for r in up.requests if r.url.path.endswith('/episodes')])==1
    count=len(up.requests)
    app.state.collections.watching.refresh_active()
    assert len(up.requests)==count # completed collections are not polled
    assert action(client,work_id,'rewatch').status_code==200
    count=len(up.requests)
    app.state.collections.watching.refresh_active()
    assert len(up.requests)>count and len(up.writes)==1


def test_requests_have_total_http_attempt_budget_on_retries(watching):
    app,client,work_id,up=watching
    up.page_size=1
    original=up.__call__
    attempts={}
    def flaky(request):
        offset=str(request.url.params.get('offset',''))
        if request.url.path.endswith('/episodes'):
            attempts[offset]=attempts.get(offset,0)+1
            if attempts[offset]<3:
                up.requests.append(request)
                return httpx.Response(502)
        return original(request)
    up.episodes=[up.chapter(1000+i,0,i,0) for i in range(20)]
    app.state.collections.provider.close()
    app.state.collections.provider=Bangumi('synthetic','fixture/AniTrace/0.1',
        transport=httpx.MockTransport(flaky),sleep=lambda _:None)
    result=chapters(client,work_id)
    assert result.status_code==502
    assert len(up.requests)<=24
    with app.state.database.sessions() as session:
        assert session.get(EpisodeSnapshot,work_id) is None


def test_new_routes_auth_csrf_extra_fields_and_cross_work_references(watching):
    app,client,work_id,up=watching
    schema=client.get('/api/v1/openapi.json').json()
    for suffix in ('watch-actions','episode-collection','episodes'):
        assert f'/api/v1/works/{{work_id}}/{suffix}' in schema['paths']
    payload={'action':'start','watch_time':wt(),'run_id':None,'expected_revision':None,
             'expected_collection_revision':0}
    for extra in ({'run_id':str(uuid4())},{'expected_collection_revision':True},{'source':'manual'}):
        assert write(client,'POST',f'/works/{work_id}/watch-actions',payload|extra).status_code==422
    client.headers.pop('Authorization')
    assert chapters(client,work_id).status_code==401
    assert write(client,'POST',f'/works/{work_id}/watch-actions',payload).status_code==401
    login=client.post('/api/v1/auth/login',headers={'Origin':app.state.settings.public_origin},
        json={'username':'admin','password':'synthetic history password'})
    assert login.status_code==200
    assert write(client,'POST',f'/works/{work_id}/watch-actions',payload).status_code==403
    assert not up.requests


def test_intent_wal_restore_migration_and_portable_validation(watching,tmp_path):
    from app.services.portability import backup_database,restore_database,validate_document,PortabilityError
    from app.db.session import Database,migration_config
    from alembic import command
    app,client,work_id,up=watching
    up.failure='lost'
    pending=action(client,work_id,'rewatch'); assert pending.status_code==202
    backup=tmp_path/'backup.sqlite3'; backup_database(app.state.database.path,backup)
    restored_path=tmp_path/'restored.sqlite3'; restore_database(backup,restored_path)
    restored=Database(restored_path)
    with restored.sessions() as session:
        assert session.get(Operation,pending.json()['intent_id']).state=='uncertain'
        assert session.get(WatchIntent,pending.json()['intent_id']).local_result=='pending'
        assert session.scalar(select(EpisodeSnapshot)) is None
    restored.engine.dispose()
    assert len(up.writes)==1
    document=export_database(app.state.database.path)
    for change in ('hash','reference','key','extra'):
        invalid=copy.deepcopy(document); intent=invalid['history']['intents'][0]
        if change=='hash': intent['payload']['watch_time']=wt('year','2010')
        if change=='reference': intent['run_id']=str(uuid4())
        if change=='key': invalid['history']['intents'].append(copy.deepcopy(intent))
        if change=='extra': intent['token']='synthetic-forbidden'
        with pytest.raises(PortabilityError): validate_document(invalid)
    with pytest.raises(ValueError,match='intentions'):
        command.downgrade(migration_config(app.state.database.path),'0005_watch_history')


def test_0005_upgrade_preserves_operation_rows_and_history(watching,tmp_path):
    import sqlite3
    from alembic import command
    from app.db.session import Database,migration_config
    from app.cli import migrate_production
    from app.config import Settings
    # Build a self-contained previous-head fixture without using current ORM defaults.
    path=tmp_path/'old'/'anitrace.sqlite3'; path.parent.mkdir()
    command.upgrade(migration_config(path),'0005_watch_history')
    work_id=str(uuid4()); operation_id=str(uuid4()); key=str(uuid4())
    with sqlite3.connect(path) as connection:
        connection.execute("UPDATE instance SET mode='production'")
        connection.execute("INSERT INTO works(id,bangumi_subject_id,name,name_cn,summary,metadata_checked_at,created_at) VALUES(?,333,'Keep','保留','','now','now')",(work_id,))
        connection.execute("INSERT INTO operations(id,kind,state,request_key,work_id,target_status,expected_revision,payload_hash,created_at) VALUES(?,'collection_write','uncertain',?,?,'watching',0,?,'now')",(operation_id,key,work_id,'a'*64))
        before=connection.execute('SELECT * FROM operations').fetchall()
    backup=migrate_production(Settings(data_dir=path.parent))
    with sqlite3.connect(backup) as connection:
        assert connection.execute('SELECT version_num FROM alembic_version').fetchone()[0]=='0005_watch_history'
    with sqlite3.connect(path) as connection:
        assert connection.execute('SELECT * FROM operations').fetchall()==before
        assert connection.execute('PRAGMA foreign_key_check').fetchall()==[]
        assert connection.execute('SELECT COUNT(*) FROM watch_intents').fetchone()[0]==0


def test_remote_chapter_change_is_not_overwritten_and_actual_snapshot_is_retained(watching):
    app,client,work_id,up=watching
    revision=chapters(client,work_id).json()['episode_revision']
    up.episodes[1]['type']=3
    result=set_chapters(client,work_id,[102],revision=revision)
    assert result.status_code==409 and result.json()['error']['code']=='STATE_CHANGED' and not up.writes
    current=chapters(client,work_id).json()
    assert current['items'][1]['episode_status']=='dropped' and current['episode_revision']>revision
    assert set_chapters(client,work_id,[102],revision=current['episode_revision']).status_code==200
    assert len(up.writes)==1


def test_detected_side_effect_survives_json_even_if_chapter_readback_fails(watching,tmp_path):
    from app.db.session import Database
    app,client,work_id,up=watching
    assert action(client,work_id,'rewatch').status_code==200
    revision=chapters(client,work_id).json()['episode_revision']
    original=up.__call__
    def fail_after_write(request):
        response=original(request)
        if request.method=='PUT': up.read_failure=True
        return response
    app.state.collections.provider.close()
    app.state.collections.provider=Bangumi('synthetic','fixture/AniTrace/0.1',
        transport=httpx.MockTransport(fail_after_write),sleep=lambda _:None)
    up.side_effect=True
    result=set_chapters(client,work_id,[102],revision=revision)
    assert result.status_code==202
    with app.state.database.sessions() as session:
        intent=session.get(WatchIntent,result.json()['intent_id'])
        assert intent.episode_side_effect and intent.result_body is None
    document=export_database(app.state.database.path)
    path=tmp_path/'side-effect.sqlite3'; import_document(document,path)
    restored=Database(path)
    with restored.sessions() as session:
        assert session.get(ProviderState,'bangumi').episode_writes_blocked
    restored.engine.dispose()
    assert len(up.writes)==2 # rewatch, one chapter write; zero corrective write


def test_single_episode_uses_two_target_reads_and_preserves_full_scan_age(watching):
    app, client, work_id, up = watching
    up.page_size = 1
    before = chapters(client, work_id).json()
    up.requests.clear()
    result = set_chapters(client, work_id, [102], revision=before['episode_revision'])
    assert result.status_code == 200
    after = chapters(client, work_id).json()
    assert [r.method for r in up.requests if r.url.path.endswith('/episodes/102')] == ['GET', 'PUT', 'GET']
    assert not any(r.url.path.endswith('/episodes') for r in up.requests)
    assert after['checked_at'] == before['checked_at']
    assert after['items'][1]['episode_status'] == 'completed'
    assert after['items'][::2] == before['items'][::2]
    up.episodes[2]['episode']['subject_id'] = up.subject + 1
    assert set_chapters(client, work_id, [103]).json()['error']['code'] == 'EPISODE_MISMATCH'
    assert len(up.writes) == 1
