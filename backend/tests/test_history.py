import copy
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

from alembic import command
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
import httpx
from pydantic import TypeAdapter, ValidationError
import pytest
from sqlalchemy import event, func, select
from sqlalchemy.exc import IntegrityError

from app.api.history_schemas import UNKNOWN, WatchTime
from app.auth.service import COOKIE_NAME
from app.cli import migrate_production
from app.config import Settings
from app.db.models import (CollectionSnapshot, HistoryMutation, LoginSession, MediaObservation,
    ResumePoint, WatchBaseline, WatchEpisode, WatchRecord, WatchRun, Work)
from app.db.session import Database, migration_config
from app.main import create_app
from app.providers.bangumi import Bangumi, EpisodeDetail, ProviderError
from app.services.bangumi import apply_snapshot
from app.services.portability import (PortabilityError, backup_database, encode_document, export_database,
    import_document, load_document, restore_database, validate_document)
from app.services.resources import utc_now

ROOT = Path(__file__).resolve().parents[2]
ADAPTER = TypeAdapter(WatchTime)


def wt(precision='day', value='2018-07-03', zone='Asia/Singapore'):
    return {'precision': precision, 'value': value, 'timezone': zone}


@pytest.fixture
def history(tmp_path):
    original = load_document(ROOT / 'docs/contracts/export-v1.example.json')
    path = tmp_path / 'anitrace.sqlite3'
    import_document(original, path)
    settings = Settings(data_dir=tmp_path, public_origin='https://test.example', admin_username='admin',
        password_hash=PasswordHasher().hash('synthetic history password'), agent_token='a'*48, auto_sync=False)
    app = create_app(settings=settings)
    ids = [work['id'] for work in original['works']]
    database = app.state.database
    with database.sessions.begin() as session:
        second = str(uuid4())
        session.add(Work(id=second, bangumi_subject_id=999999, name='Other', name_cn='其他作品', summary='',
            metadata_checked_at=utc_now(), created_at=utc_now()))
        session.flush()
        session.add(CollectionSnapshot(work_id=second, present=False, status=None, revision=0, missing_runs=0))
        for ep, work_id, sort, kind in ((101, ids[0], 1, 0), (102, ids[0], 8.5, 0),
                                      (103, ids[0], 1, 1), (104, second, 1, 0)):
            session.add(WatchEpisode(episode_id=ep, work_id=work_id, episode_type=kind,
                sort=sort, name=f'Episode {ep}', name_cn='章节'))
    with TestClient(app, base_url=settings.public_origin,
                    headers={'Authorization': 'Bearer ' + settings.agent_token}) as client:
        yield app, client, ids[0], second


def write(client, method, path, payload, key=None):
    return client.request(method, '/api/v1' + path, json=payload,
                          headers={'Idempotency-Key': key or str(uuid4())})


def record(client, work_id, watch_time=None, **kwargs):
    return write(client, 'POST', f'/works/{work_id}/watch-records',
        {'kind': 'work_completed', 'watch_time': watch_time or UNKNOWN, **kwargs})


def seed_run(app, work_id, state='active', start=None):
    key = str(uuid4())
    with app.state.database.sessions.begin() as session:
        session.add(WatchRun(id=key, work_id=work_id, state=state,
            result='unknown' if state == 'ended' else None, start_time=start or UNKNOWN,
            end_time=UNKNOWN, revision=1, created_at=utc_now(), state_reason='explicit'))
        collection = session.get(CollectionSnapshot, work_id)
        collection.present, collection.status = True, 'watching'
    return key


def test_viewing_numbers_are_local_and_baselines_or_loose_episodes_never_offset_them(history):
    app, client, work_id, _ = history
    write(client, 'PUT', f'/works/{work_id}/watch-baseline', {
        'previously_watched': True, 'watch_time': UNKNOWN, 'expected_revision': 0})
    write(client, 'POST', f'/works/{work_id}/watch-records', {
        'kind': 'episode_completed', 'episode_id': 101, 'watch_time': UNKNOWN})
    page = client.get(f'/api/v1/works/{work_id}/viewings').json()
    assert page['total'] == 0 and page['loose_episode_count'] == 1
    run = seed_run(app, work_id)
    page = client.get(f'/api/v1/works/{work_id}/viewings').json()
    assert page['total'] == 1 and page['items'][0]['number'] == 1
    assert page['items'][0]['run']['id'] == run and page['items'][0]['completion'] is None
    assert client.get(f'/api/v1/works/{work_id}/viewings', headers={'Authorization': ''}).status_code == 401
    assert client.get(f'/api/v1/works/{uuid4()}/viewings').status_code == 404
    assert client.get(f'/api/v1/works/{work_id}/viewings', params={'limit': 101}).status_code == 422
    assert app.state.collections.provider is None


def test_local_viewings_unify_runs_and_independent_completions_without_double_counting(history):
    app, client, work_id, _ = history
    run = seed_run(app, work_id)
    record(client, work_id, run_id=run)
    one = record(client, work_id).json()['record']
    two = record(client, work_id).json()['record']
    with app.state.database.sessions.begin() as session:
        session.add(WatchRun(id=str(uuid4()), work_id=work_id, state='draft', result=None,
            start_time=UNKNOWN, end_time=UNKNOWN, revision=1, created_at=utc_now(), state_reason='explicit'))
    page = client.get(f'/api/v1/works/{work_id}/viewings').json()
    assert page['total'] == 3
    assert [v['number'] for v in page['items']] == [3, 2, 1]
    assert [v['completion']['id'] for v in page['items'] if v['completion']] == [two['id'], one['id']]
    assert sum(v['run'] is not None for v in page['items']) == 1
    # Attached terminal records belong to their run, never a second viewing.
    assert page['items'][-1]['run']['id'] == run


def test_viewing_pagination_and_date_corrections_follow_remembered_dates(history):
    _, client, work_id, _ = history
    ids = [record(client, work_id, wt('year', str(1990 + i))).json()['record']['id'] for i in range(26)]
    first = client.get(f'/api/v1/works/{work_id}/viewings', params={'limit': 24}).json()
    second = client.get(f'/api/v1/works/{work_id}/viewings', params={'limit': 24, 'offset': 24}).json()
    assert first['total'] == second['total'] == 26
    assert [v['number'] for v in first['items'] + second['items']] == list(range(26, 0, -1))
    assert [v['completion']['id'] for v in first['items'] + second['items']] == ids[::-1]
    assert write(client, 'PATCH', f'/watch-records/{ids[0]}', {
        'expected_revision': 1, 'watch_time': wt('year', '2026')}).status_code == 200
    refreshed = client.get(f'/api/v1/works/{work_id}/viewings').json()
    assert refreshed['items'][0]['completion']['id'] == ids[0]
    assert refreshed['items'][0]['number'] == 26
    oldest = client.get(f'/api/v1/works/{work_id}/viewings', params={'offset': 25}).json()
    assert oldest['items'][0]['completion']['id'] == ids[1]


def test_viewing_retraction_and_same_key_replay_do_not_resurrect_a_viewing(history):
    _, client, work_id, _ = history
    key = str(uuid4())
    result = write(client, 'POST', f'/works/{work_id}/watch-records', {
        'kind': 'work_completed', 'watch_time': UNKNOWN}, key)
    row = result.json()['record']
    record(client, work_id)
    assert client.get(f'/api/v1/works/{work_id}/viewings').json()['total'] == 2
    assert write(client, 'POST', f'/watch-records/{row["id"]}/retract', {'expected_revision': 1}).status_code == 200
    assert write(client, 'POST', f'/works/{work_id}/watch-records', {
        'kind': 'work_completed', 'watch_time': UNKNOWN}, key).json() == result.json()
    page = client.get(f'/api/v1/works/{work_id}/viewings').json()
    assert page['total'] == 1 and page['items'][0]['number'] == 1


def test_viewing_projection_is_readonly_and_portable(history, tmp_path):
    app, client, work_id, _ = history
    record(client, work_id, wt('year', '2018'))
    record(client, work_id)
    original = export_database(app.state.database.path)
    page = client.get(f'/api/v1/works/{work_id}/viewings').json()
    assert export_database(app.state.database.path)['history'] == original['history']
    imported = tmp_path / 'viewings.sqlite3'
    import_document(original, imported)
    from app.services.history import viewings
    with Database(imported).sessions() as session:
        assert viewings(session, work_id, 24, 0) == page


def test_loose_episode_timeline_excludes_whole_viewings_and_baseline(history):
    _, client, work_id, _ = history
    record(client, work_id)
    write(client, 'PUT', f'/works/{work_id}/watch-baseline', {
        'previously_watched': True, 'watch_time': UNKNOWN, 'expected_revision': 0})
    ep = write(client, 'POST', f'/works/{work_id}/watch-records', {
        'kind': 'episode_completed', 'episode_id': 101, 'watch_time': UNKNOWN}).json()['record']
    page = client.get('/api/v1/timeline', params={
        'work_id': work_id, 'standalone': True, 'episodes_only': True, 'time': 'unknown'}).json()
    assert page['total'] == 1 and page['items'][0]['id'] == ep['id']


@pytest.mark.parametrize('value', [UNKNOWN, wt(), wt('month','2018-07'), wt('year','2018'),
    wt('exact','2018-06-30T16:30:00Z'),
    {'precision':'range','from_date':'2018-06-01','to_date':'2018-08-01','timezone':'Asia/Singapore'}])
def test_time_precision_roundtrip(value):
    normalized = ADAPTER.validate_python(value).model_dump(mode='json')
    assert ADAPTER.validate_python(normalized).model_dump(mode='json') == normalized


@pytest.mark.parametrize('value', [wt('day','2018-02-29'), wt('month','2018-13'), wt('year','0000'),
    wt('exact','2018-01-01T12:00:00'), wt('day','2018-07-03','not/a-zone'),
    wt('exact','9999-12-31T23:59:59-12:00'), wt('exact','2018-01-01T12Z'),
    {'precision':'unknown','value':'2018'}, {'precision':'unknown','timezone':'UTC'},
    {'precision':'range','from_date':'2020-07-02','to_date':'2020-07-01','timezone':'UTC'}])
def test_invalid_watch_time(value):
    with pytest.raises(ValidationError): ADAPTER.validate_python(value)


def test_timeline_intersection_unknown_pagination_cross_midnight_and_no_upstream(history):
    app, client, work_id, other = history
    times = [wt('year','2018'), wt('month','2018-07'), wt('day','2018-08-01'), UNKNOWN,
             wt('exact','2018-06-30T16:30:00Z'),
             {'precision':'range','from_date':'2018-06-01','to_date':'2018-07-01','timezone':'UTC'}]
    for value in times:
        response = record(client, work_id, value)
        assert response.status_code == 201, response.text
        saved = response.json()['record']
        assert saved['watch_time'] == value and saved['source'] == {'kind':'manual','import_id':None}
        assert saved['recorded_at'].startswith('2026-') or datetime.fromisoformat(saved['recorded_at']).year >= 2026
        assert response.json()['remote_operation_id'] is None
    params = {'from_date':'2018-07-01','to_date':'2018-07-31','timezone':'Asia/Singapore','limit':2}
    response = client.get('/api/v1/timeline', params=params)
    assert response.status_code == 200, response.text
    page = response.json()
    assert page['total'] == 4 and page['unknown_total'] == 1 and len(page['items']) == 2
    second = client.get('/api/v1/timeline', params=params | {'offset':2}).json()
    assert len({row['id'] for row in page['items'] + second['items']}) == 4
    assert client.get('/api/v1/timeline', params={'work_id':other}).json()['total'] == 0
    assert client.get('/api/v1/timeline', params={'time':'unknown'}).json()['total'] == 1
    utc = client.get('/api/v1/timeline', params=params | {'timezone':'UTC'}).json()
    assert utc['total'] == 3
    assert client.get('/api/v1/timeline', params={'work_id':work_id}).json()['total'] == 5
    # All history reads succeed with neither external integration configured.
    assert app.state.collections.provider is None and app.state.media.provider is None


def test_baseline_does_not_count_as_a_new_completion_or_change_collection(history):
    app, client, work_id, _ = history
    before = export_database(app.state.database.path)['works']
    payload = {'previously_watched':True, 'watch_time':UNKNOWN, 'expected_revision':0}
    response = write(client, 'PUT', f'/works/{work_id}/watch-baseline', payload)
    assert response.status_code == 201, response.text
    saved = response.json()['baseline']
    assert 'kind' not in saved and 'run_id' not in saved
    assert write(client,'PUT',f'/works/{work_id}/watch-baseline',payload).status_code == 409
    response = write(client,'PUT',f'/works/{work_id}/watch-baseline',payload | {
        'watch_time':wt('year','2018'),'expected_revision':1})
    assert response.status_code == 200 and response.json()['baseline']['revision'] == 2
    page = client.get('/api/v1/timeline').json()
    assert page['total'] == 1 and page['items'][0]['item_type'] == 'baseline'
    assert client.get(f'/api/v1/works/{work_id}/watching').json()['baseline']['id'] == saved['id']
    with app.state.database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(WatchRecord)) == 0
    assert export_database(app.state.database.path)['works'] == before


def test_two_independent_completions_same_day_and_stable_exact_normalization(history):
    _, client, work_id, _ = history
    for _ in range(2): assert record(client, work_id, wt()).status_code == 201
    key = str(uuid4())
    path = f'/works/{work_id}/watch-records'
    payload = {'kind':'work_completed','watch_time':wt('exact','2018-07-01T00:30:00+08:00')}
    first = write(client,'POST',path,payload,key)
    assert first.status_code == 201
    normalized = payload | {'watch_time':wt('exact','2018-06-30T16:30:00Z')}
    assert write(client,'POST',path,normalized,key).json() == first.json()
    assert client.get('/api/v1/timeline').json()['total'] == 3


def test_record_revision_correction_retraction_and_durable_creation_key(history):
    app, client, work_id, _ = history
    path = f'/works/{work_id}/watch-records'
    key = str(uuid4()); payload = {'kind':'work_completed','watch_time':wt()}
    first = write(client,'POST',path,payload,key).json()
    record_id = first['record']['id']
    assert write(client,'PATCH',f'/watch-records/{record_id}',{
        'expected_revision':0,'watch_time':UNKNOWN}).status_code == 409
    correction = write(client,'PATCH',f'/watch-records/{record_id}',{
        'expected_revision':1,'watch_time':UNKNOWN})
    assert correction.status_code == 200 and correction.json()['record']['revision'] == 2
    assert client.get('/api/v1/timeline').json()['total'] == 0
    assert client.get('/api/v1/timeline',params={'time':'unknown'}).json()['total'] == 1
    retract = write(client,'POST',f'/watch-records/{record_id}/retract',{'expected_revision':2})
    assert retract.status_code == 200 and retract.json()['record']['retracted']
    unchanged = write(client,'POST',f'/watch-records/{record_id}/retract',{'expected_revision':3})
    assert unchanged.json()['local_result'] == 'unchanged' and unchanged.json()['record']['revision'] == 3
    assert write(client,'POST',path,payload,key).json() == first
    assert client.get('/api/v1/timeline',params={'time':'unknown'}).json()['total'] == 0
    assert write(client,'POST',path,payload | {'watch_time':UNKNOWN},key).status_code == 409
    with app.state.database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(WatchRecord)) == 1
        assert session.scalar(select(WatchRecord)).retracted


def test_concurrent_same_key_and_competing_revision_are_atomic(history):
    app, client, work_id, _ = history
    key = str(uuid4()); payload = {'kind':'work_completed','watch_time':UNKNOWN}
    with ThreadPoolExecutor(max_workers=4) as executor:
        responses = list(executor.map(lambda _: write(client,'POST',f'/works/{work_id}/watch-records',payload,key), range(4)))
    assert {r.status_code for r in responses} == {201}
    assert len({r.json()['record']['id'] for r in responses}) == 1
    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(lambda _: write(client,'PUT',f'/works/{work_id}/watch-baseline',{
            'previously_watched':True,'watch_time':UNKNOWN,'expected_revision':0}),range(2)))
    assert sorted(r.status_code for r in responses) == [201,409]


def test_cross_work_references_and_strict_input_fail_without_writes(history):
    app, client, work_id, other = history
    other_run = seed_run(app, other)
    assert record(client,work_id,run_id=other_run).status_code == 422
    assert record(client,work_id,kind='episode_completed',episode_id=104).status_code == 422
    assert write(client,'PUT',f'/works/{work_id}/resume-point',{
        'run_id':other_run,'episode_id':101,'position_seconds':None,'expected_revision':0}).status_code == 422
    bad = [ {'episode_id':101}, {'run_id':'wrong'}, {'source':{'kind':'manual'}},
            {'kind':'episode_completed'}, {'sync_episode':True}, {'sync_episode':0},
            {'kind':'episode_completed','episode_id':True}, {'recorded_at':utc_now()} ]
    for extra in bad:
        assert record(client,work_id,**extra).status_code == 422, extra
    assert write(client,'PUT',f'/works/{work_id}/watch-baseline',{
        'previously_watched':1,'watch_time':UNKNOWN,'expected_revision':0}).status_code == 422
    assert client.get('/api/v1/timeline',params={'run_id':other_run,'work_id':work_id}).status_code == 422
    for params in ({'limit':0},{'offset':-1},{'timezone':'fake/zone'},
                   {'time':'unknown','from_date':'2020-01-01'}, {'from_date':'2020-02-01','to_date':'2020-01-01'}):
        assert client.get('/api/v1/timeline',params=params).status_code == 422
    with app.state.database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(WatchRecord)) == 0
        assert session.scalar(select(func.count()).select_from(HistoryMutation)) == 0


def test_resume_point_is_scoped_and_does_not_make_watching_facts(history):
    app, client, work_id, _ = history
    run = seed_run(app,work_id)
    for run_id, ep in ((None,101),(run,102)):
        result = write(client,'PUT',f'/works/{work_id}/resume-point',{
            'run_id':run_id,'episode_id':ep,'position_seconds':None,'expected_revision':0})
        assert result.status_code == 201, result.text
    watching = client.get(f'/api/v1/works/{work_id}/watching',params={'offset':100}).json()
    assert watching['runs'] == [] and watching['total'] == 1
    assert watching['current_run']['id'] == run and watching['resume_point']['episode_id'] == 102
    assert client.get('/api/v1/timeline',params={'time':'unknown'}).json()['total'] == 0
    with app.state.database.sessions.begin() as session:
        session.get(WatchRun,run).state = 'ended'; session.get(WatchRun,run).result = 'unknown'
    next_run = seed_run(app,work_id)
    assert client.get(f'/api/v1/works/{work_id}/watching').json()['resume_point'] is None
    assert next_run != run


def test_run_completion_unique_basis_retraction_and_date_correction(history):
    app, client, work_id, _ = history
    run = seed_run(app,work_id,start=wt('year','2018'))
    created = record(client,work_id,wt('year','2019'),run_id=run)
    assert created.status_code == 201, created.text
    result = created.json()
    assert result['run']['result'] == 'completed'
    assert record(client,work_id,run_id=run).status_code == 409
    patch = write(client,'PATCH',f'/watch-runs/{run}',{
        'expected_revision':result['run']['revision'],'end_time':wt('year','2020')})
    assert patch.status_code == 200, patch.text
    page = client.get('/api/v1/timeline',params={'run_id':run}).json()
    assert page['items'][0]['watch_time']['value'] == '2020'
    invalid = write(client,'PATCH',f'/watch-runs/{run}',{
        'expected_revision':patch.json()['run']['revision'],'start_time':wt('year','2021')})
    assert invalid.status_code == 422
    row = page['items'][0]
    retracted = write(client,'POST',f"/watch-records/{row['id']}/retract",{'expected_revision':row['revision']})
    assert retracted.status_code == 200
    assert retracted.json()['run']['state'] == 'ended' and retracted.json()['run']['result'] == 'unknown'


def test_moving_completion_recalculates_both_runs_and_rejects_occupied_target(history):
    app, client, work_id, _ = history
    first = seed_run(app,work_id,state='ended'); second = seed_run(app,work_id,state='ended')
    row = record(client,work_id,wt(),run_id=first).json()['record']
    moved = write(client,'PATCH',f"/watch-records/{row['id']}",{'expected_revision':1,'run_id':second})
    assert moved.status_code == 200
    with app.state.database.sessions() as session:
        assert session.get(WatchRun,first).result == 'unknown'
        assert session.get(WatchRun,second).result == 'completed'
    another = record(client,work_id,wt(),run_id=first).json()['record']
    conflict = write(client,'PATCH',f"/watch-records/{another['id']}",{'expected_revision':1,'run_id':second})
    assert conflict.status_code == 409
    assert validate_document(export_database(app.state.database.path))['history']['records']


@pytest.mark.parametrize('status,expected', [('wish','paused'),('on_hold','paused'),
    ('watching','active'),('completed','ended'),('dropped','paused'),(None,'ended')])
def test_snapshot_lifecycle_does_not_invent_watching_dates(history,status,expected):
    app, client, work_id, _ = history
    run_id = seed_run(app,work_id,state='paused' if status == 'watching' else 'active')
    with app.state.database.sessions.begin() as session:
        apply_snapshot(session.get(CollectionSnapshot,work_id),status)
    with app.state.database.sessions() as session:
        run = session.get(WatchRun,run_id)
        assert run.state == expected and run.end_time == UNKNOWN
        assert run.result == ('unknown' if expected == 'ended' else None)
        assert session.scalar(select(func.count()).select_from(WatchRecord)) == 0


def test_auth_csrf_mixture_and_openapi(history):
    app, client, work_id, _ = history
    schema = client.get('/api/v1/openapi.json').json()
    assert '/api/v1/timeline' in schema['paths']
    client.headers.pop('Authorization')
    assert client.get('/api/v1/timeline').status_code == 401
    assert record(client,work_id).status_code == 401
    login = client.post('/api/v1/auth/login',headers={'Origin':app.state.settings.public_origin},
        json={'username':'admin','password':'synthetic history password'})
    assert login.status_code == 200
    assert record(client,work_id).status_code == 403
    good = client.post(f'/api/v1/works/{work_id}/watch-records',
        headers={'Origin':app.state.settings.public_origin,'X-CSRF-Token':login.json()['csrf_token'],'Idempotency-Key':str(uuid4())},
        json={'kind':'work_completed','watch_time':UNKNOWN})
    assert good.status_code == 201
    client.headers['Authorization'] = 'Bearer ' + app.state.settings.agent_token
    assert client.get('/api/v1/timeline').status_code == 400


def test_storage_failure_rolls_back_fact_and_dedupe_identity(history,monkeypatch):
    app, client, work_id, _ = history
    from sqlalchemy.orm import Session
    from sqlalchemy.exc import OperationalError
    def fail(*args): raise OperationalError('fixture',{},Exception('disk failure'))
    monkeypatch.setattr(Session,'commit',fail)
    assert record(client,work_id).status_code == 503
    with app.state.database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(WatchRecord)) == 0
        assert session.scalar(select(func.count()).select_from(HistoryMutation)) == 0


def test_export_http_reports_oversize_without_returning_partial_data(history):
    app,client,work_id,_=history
    with app.state.database.sessions.begin() as session:
        session.get(Work,work_id).summary='x'*(20*1024*1024)
    response=client.get('/api/v1/export')
    assert response.status_code==413 and response.json()['error']['code']=='EXPORT_TOO_LARGE'
    assert len(response.content)<1024 and 'attachment' not in response.headers


def test_run_patch_updates_facts_and_retraction_clears_start(history):
    app,client,work_id,_=history
    run_id=seed_run(app,work_id,state='ended')
    saved=write(client,'PATCH',f'/watch-runs/{run_id}',{'expected_revision':1,
        'start_time':wt('year','2018'),'end_time':wt('year','2019'),'result':'completed'})
    assert saved.status_code==200, saved.text
    rows=client.get('/api/v1/timeline',params={'run_id':run_id}).json()['items']
    assert {row['kind'] for row in rows}=={'started','work_completed'}
    changed=write(client,'PATCH',f'/watch-runs/{run_id}',{'expected_revision':saved.json()['run']['revision'],
        'result':'abandoned'})
    assert changed.status_code==200
    rows=client.get('/api/v1/timeline',params={'run_id':run_id}).json()['items']
    assert {row['kind'] for row in rows}=={'started','abandoned'}
    started=next(row for row in rows if row['kind']=='started')
    retract=write(client,'POST',f"/watch-records/{started['id']}/retract",{'expected_revision':started['revision']})
    assert retract.status_code==200 and retract.json()['run']['start_time']==UNKNOWN
    assert validate_document(export_database(app.state.database.path))['history']['runs']
    active=seed_run(app,work_id)
    assert write(client,'PATCH',f'/watch-runs/{active}',{'expected_revision':1,'result':'completed'}).status_code==422
    assert write(client,'PATCH',f'/watch-runs/{active}',{'expected_revision':1}).status_code==422


def test_manual_baseline_correction_preserves_import_identity(history):
    app,client,work_id,_=history
    source={'kind':'bangumi_baseline','import_id':str(uuid4())}
    with app.state.database.sessions.begin() as session:
        session.add(WatchBaseline(id=str(uuid4()),work_id=work_id,watch_time=UNKNOWN,source=source,revision=1))
    changed=write(client,'PUT',f'/works/{work_id}/watch-baseline',{
        'previously_watched':True,'watch_time':wt('month','2018-07'),'expected_revision':1})
    assert changed.status_code==200 and changed.json()['baseline']['source']==source


def test_minimal_episode_identity_read_checked_and_reused(history):
    app, client, work_id, other = history
    calls = []
    with app.state.database.sessions() as session: subject = session.get(Work,work_id).bangumi_subject_id
    def handle(request):
        calls.append(request)
        return httpx.Response(200,json={'id':777,'subject_id':subject,'type':0,'sort':8.5,'name':'8.5','name_cn':''})
    provider = Bangumi('synthetic','fixture/AniTrace/0.1',transport=httpx.MockTransport(handle))
    app.state.collections.provider = provider
    created = record(client,work_id,kind='episode_completed',episode_id=777)
    assert created.status_code == 201, created.text
    assert record(client,work_id,kind='episode_completed',episode_id=777).status_code == 201
    assert len(calls) == 1 and calls[0].method == 'GET' and calls[0].url.path == '/v0/episodes/777'
    assert record(client,other,kind='episode_completed',episode_id=777).status_code == 422
    assert export_database(app.state.database.path)['history']['episodes'][-1]['sort'] == 8.5


@pytest.mark.parametrize('override', [{'subject_id':1}, {'id':778}, {'sort':float('inf')}, {'type':8}])
def test_episode_provider_rejects_invalid_detail(history,override):
    app,client,work_id,_ = history
    with app.state.database.sessions() as session: subject = session.get(Work,work_id).bangumi_subject_id
    data = {'id':777,'subject_id':subject,'type':0,'sort':8.5,'name':'8.5','name_cn':''} | override
    # Invalid nonfinite JSON is deliberately sent as raw bytes.
    provider = Bangumi('synthetic','fixture/AniTrace/0.1',transport=httpx.MockTransport(
        lambda request:httpx.Response(200,content=json.dumps(data),headers={'Content-Type':'application/json'})))
    app.state.collections.provider=provider
    response=record(client,work_id,kind='episode_completed',episode_id=777)
    assert response.status_code == (422 if 'subject_id' in override else 502)
    with app.state.database.sessions() as session:
        assert session.get(WatchEpisode,777) is None
        assert session.scalar(select(func.count()).select_from(WatchRecord)) == 0


def test_history_views_expose_local_chapter_names_without_provider_reads(history):
    app, client, work_id, _ = history
    created = write(client, 'POST', f'/works/{work_id}/watch-records', {
        'kind': 'episode_completed', 'episode_id': 102, 'watch_time': wt(), 'sync_episode': False})
    assert created.status_code == 201
    response = client.get('/api/v1/timeline', params={'work_id': work_id}).json()
    item = response['items'][0]
    assert item['episode'] == {'episode_id': 102, 'work_id': work_id, 'episode_type': 0,
                              'sort': 8.5, 'name': 'Episode 102', 'name_cn': '章节'}
    watching = client.get(f'/api/v1/works/{work_id}/watching').json()
    assert [ep['episode_id'] for ep in watching['episodes']] == [101, 102, 103]
    assert watching['episodes'][2]['episode_type'] == 1
    # No provider is configured: these views must remain entirely local.
    assert app.state.collections.provider is None


def test_timeline_chapter_enrichment_is_batched(history):
    app, client, work_id, _ = history
    for _ in range(24):
        assert write(client, 'POST', f'/works/{work_id}/watch-records', {
            'kind': 'episode_completed', 'episode_id': 101, 'watch_time': wt(), 'sync_episode': False}).status_code == 201
    statements = []
    def count(_conn, _cursor, statement, _parameters, _context, _many):
        if 'watch_episodes' in statement.lower():
            statements.append(statement)
    event.listen(app.state.database.engine, 'before_cursor_execute', count)
    try:
        response = client.get('/api/v1/timeline', params={'work_id': work_id})
        assert response.status_code == 200
        assert len(response.json()['items']) == 24
        assert all(item['episode']['episode_id'] == 101 for item in response.json()['items'])
        assert len(statements) == 1
    finally:
        event.remove(app.state.database.engine, 'before_cursor_execute', count)


def test_calendar_uses_real_days_and_timezone_without_coarse_date_invention(history):
    app, client, work_id, _ = history
    for watch_time in (wt('year', '2018'), wt('month', '2018-07'),
                       {'precision': 'range', 'from_date': '2018-07-01', 'to_date': '2018-07-31', 'timezone': 'UTC'},
                       UNKNOWN, wt('exact', '2018-06-30T16:30:00Z'), wt('day', '2018-07-03', 'Pacific/Kiritimati')):
        assert record(client, work_id, watch_time).status_code == 201
    baseline = write(client, 'PUT', f'/works/{work_id}/watch-baseline', {
        'previously_watched': True, 'watch_time': wt('day', '2018-07-04'), 'expected_revision': 0})
    assert baseline.status_code == 201
    result = client.get('/api/v1/timeline/calendar', params={
        'from_date': '2018-07-01', 'to_date': '2018-07-31', 'timezone': 'Asia/Singapore'})
    assert result.status_code == 200, result.text
    assert result.json()['days'] == [
        {'date': '2018-07-01', 'record_count': 1, 'work_count': 1},
        {'date': '2018-07-03', 'record_count': 1, 'work_count': 1},
        {'date': '2018-07-04', 'record_count': 1, 'work_count': 1}]
    utc = client.get('/api/v1/timeline/calendar', params={
        'from_date': '2018-07-01', 'to_date': '2018-07-31', 'timezone': 'UTC'}).json()
    assert [day['date'] for day in utc['days']] == ['2018-07-03', '2018-07-04']
    assert app.state.collections.provider is None


def test_calendar_counts_all_pages_and_excludes_retractions(history):
    _, client, work_id, _ = history
    saved = [record(client, work_id, wt()).json()['record'] for _ in range(27)]
    assert write(client, 'POST', f"/watch-records/{saved[0]['id']}/retract", {'expected_revision': 1}).status_code == 200
    result = client.get('/api/v1/timeline/calendar', params={
        'from_date': '2018-07-01', 'to_date': '2018-07-31'}).json()
    assert result['days'] == [{'date': '2018-07-03', 'record_count': 26, 'work_count': 1}]


@pytest.mark.parametrize('params', [
    {'from_date': '2018-08-01', 'to_date': '2018-07-01'},
    {'from_date': '2018-01-01', 'to_date': '2019-01-02'},
    {'from_date': '2018-07-01', 'to_date': '2018-07-31', 'timezone': 'bad/zone'}])
def test_calendar_rejects_invalid_or_unbounded_range(history, params):
    _, client, _, _ = history
    assert client.get('/api/v1/timeline/calendar', params=params).status_code == 422


def test_standalone_query_and_distinct_run_progress_are_local_and_authenticated(history):
    app, client, work_id, _ = history
    run_id = seed_run(app, work_id)
    for ep in (101, 101, 102):
        assert write(client, 'POST', f'/works/{work_id}/watch-records', {
            'kind': 'episode_completed', 'episode_id': ep, 'run_id': run_id,
            'watch_time': wt(), 'sync_episode': False}).status_code == 201
    assert record(client, work_id, wt('year', '2017')).status_code == 201
    watching = client.get(f'/api/v1/works/{work_id}/watching').json()
    assert watching['run_progress'] == [{'run_id': run_id, 'completed_episode_count': 2}]
    standalone = client.get('/api/v1/timeline', params={'work_id': work_id, 'standalone': True}).json()
    assert standalone['total'] == 1 and standalone['items'][0]['run_id'] is None
    assert client.get('/api/v1/timeline', params={'standalone': True, 'run_id': run_id}).status_code == 422
    assert client.get('/api/v1/timeline/calendar', params={'from_date': '2018-01-01', 'to_date': '2018-02-01'},
        headers={'Authorization': ''}).status_code == 401
    assert app.state.collections.provider is None
