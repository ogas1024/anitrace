from dataclasses import replace
from datetime import datetime, timedelta, timezone
from threading import Event

import httpx
import pytest

from app.db.models import AssociationJob, Work
from app.providers.tmdb import search
from test_emby import media_app
from test_media_matching import matching_case

ROOT = '/api/v1/association-jobs'


def wait_for(jobs, kind):
    import time
    for _ in range(200):
        with jobs.sessions() as db:
            row = db.get(AssociationJob, kind)
            if row.state != 'running':
                return row
        time.sleep(.02)
    pytest.fail('job did not finish')


def test_independent_schedules_dedupe_restart_and_failures(media_app, monkeypatch):
    app, client, _, _ = media_app
    jobs = app.state.association_jobs
    assert {row['kind']: row['interval_days'] for row in client.get(ROOT).json()} == {'tmdb': 1, 'emby': 1}
    assert client.put(ROOT + '/tmdb', json={'interval_days': 0}).status_code == 422
    assert client.put(ROOT + '/tmdb', json={'interval_days': 3, 'search_enabled': True}).status_code == 422
    assert client.put(ROOT + '/tmdb', json={'interval_days': 3}).json()['interval_days'] == 3
    assert client.post(ROOT + '/tmdb/run', json={}).status_code == 202
    previous = wait_for(jobs, 'tmdb')
    assert previous.succeeded_at and '1 部收藏' in previous.message
    jobs.enqueue('tmdb', scheduled=True)
    with jobs.sessions() as db:
        assert db.get(AssociationJob, 'tmdb').attempted_at == previous.attempted_at
        assert db.get(AssociationJob, 'emby').attempted_at is None
    entered, release = Event(), Event()
    calls = []
    def fail():
        calls.append(1)
        entered.set()
        release.wait(5)
        raise ValueError()
    monkeypatch.setattr(jobs, 'scan_tmdb', fail)
    jobs.enqueue('tmdb')
    assert entered.wait(3)
    jobs.enqueue('tmdb')
    release.set()
    failed = wait_for(jobs, 'tmdb')
    assert len(calls) == 1 and failed.state == 'failed' and failed.succeeded_at == previous.succeeded_at
    with jobs.sessions.begin() as db:
        db.get(AssociationJob, 'tmdb').state = 'running'
    jobs.start()
    assert wait_for(jobs, 'tmdb').state == 'failed'


def test_due_media_task_discovers_and_respects_independent_interval(media_app):
    app, client, _, key = media_app
    matching_case(media_app)
    jobs = app.state.association_jobs
    client.put(ROOT + '/emby', json={'interval_days': 3})
    jobs.enqueue('emby', scheduled=True)
    assert wait_for(jobs, 'emby').state == 'succeeded'
    from app.db.models import MediaObservation
    from sqlalchemy import select
    with jobs.sessions.begin() as db:
        db.scalar(select(MediaObservation)).checked_at = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    assert client.get('/api/v1/works/' + key).json()['media']['state'] == 'present'
    assert client.get('/api/v1/collections?status=watching&media=present').json()['total'] == 1


def test_official_search_only_when_enabled_with_unique_title_and_date(media_app, monkeypatch):
    app, client, _, key = media_app
    jobs = app.state.association_jobs
    calls = []
    with jobs.sessions.begin() as db:
        work = db.get(Work, key)
        work.name, work.name_cn, work.air_date = 'Fixture title', '合成电影', '2011-02-03'
    def lookup(upstream, work):
        calls.append(work.id)
        return 'movie/778', []
    monkeypatch.setattr('app.services.association_jobs.search', lookup)
    jobs.enqueue('tmdb')
    assert wait_for(jobs, 'tmdb').state == 'succeeded' and not calls
    app.state.settings = app.state.media.settings = replace(app.state.settings, tmdb_token='synthetic')
    assert client.put(ROOT + '/tmdb', json={'interval_days': 2, 'search_enabled': True}).status_code == 200
    jobs.enqueue('tmdb')
    assert wait_for(jobs, 'tmdb').state == 'succeeded' and calls == [key]
    assert client.get('/api/v1/works/' + key).json()['links']['tmdb_source'] == 'tmdb'
    assert client.put('/api/v1/works/' + key + '/tmdb', json={'url': 'https://www.themoviedb.org/movie/779'}).json()['tmdb_source'] == 'manual'


def test_tmdb_search_requires_unique_exact_identity():
    work = Work(name='Fixture', name_cn='合成', air_date='2011-02-03')
    row = dict(media_type='movie', id=1, title='合成', original_title='Fixture', release_date=work.air_date)
    rows = [row]
    def handle(request):
        assert request.url.host == 'api.themoviedb.org' and request.url.path == '/3/search/multi'
        return httpx.Response(200, json=dict(page=1, total_pages=1, results=rows))
    with httpx.Client(base_url='https://api.themoviedb.org', transport=httpx.MockTransport(handle)) as client:
        assert search(client, work)[0] == 'movie/1'
        rows.append(dict(row, id=2))
        selected, suggestions = search(client, work)
        assert selected is None and len(suggestions) == 2
