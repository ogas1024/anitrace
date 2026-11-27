"""Automatic links at real HTTP/DB boundaries, with synthetic upstreams only."""
from dataclasses import replace
from datetime import date, timedelta

import httpx
import pytest
from sqlalchemy import select

from app.db.models import CollectionSnapshot, MediaBinding, Work
from app.providers.bangumi import Bangumi
from app.providers.emby import Emby, EmbyError
from test_emby import media_app, item, detail, bind, scan


def matching_case(case, *, start=1, movie=False):
    app, _, fixture, work_id = case
    with app.state.database.sessions.begin() as session:
        work = session.get(Work, work_id)
        work.name_cn, work.name, work.air_date = '龙与虎（合成验收）', 'Toradora fixture', '2008-10-02'
    fixture.rows['series']['Name'] = '龙与虎（合成验收）'
    fixture.rows['movie']['Name'] = '龙与虎（合成验收）' if movie else '另一部电影'
    fixture.rows['movie']['PremiereDate'] = '2008-10-02T00:00:00Z'
    fixture.rows['ep1']['IndexNumber'] = start
    fixture.rows['ep1']['PremiereDate'] = '2008-10-02T00:00:00Z'
    for index in range(1, 3):
        fixture.rows[f'ep{index + 1}'] = item(f'ep{index + 1}', 'Episode', SeasonId='s1', ParentIndexNumber=1,
            IndexNumber=start + index, PremiereDate=f'{date(2008, 10, 2) + timedelta(days=index * 7)}T00:00:00Z')
    calls = []
    def handle(request):
        calls.append(request)
        assert request.method == 'GET'
        if request.url.path == '/v0/subjects/123456':
            return httpx.Response(200, json={'id': 123456, 'type': 2, 'name': 'Toradora fixture', 'name_cn': '龙与虎（合成验收）',
                'date': '2008-10-02', 'platform': '剧场版' if movie else 'TV'})
        assert request.url.path == '/v0/episodes', request.url
        return httpx.Response(200, json={'total': 3, 'limit': 100, 'offset': 0, 'data': [
            {'id': 101 + i, 'subject_id': 123456, 'type': 0, 'sort': i + 1, 'name': f'fixture {i}',
             'airdate': str(date(2008, 10, 2) + timedelta(days=i * 7))} for i in range(3)]})
    app.state.collections.settings = replace(app.state.collections.settings, bangumi_token='synthetic-bangumi')
    app.state.media.settings = replace(app.state.media.settings, bangumi_token='synthetic-bangumi')
    app.state.collections.provider = Bangumi('synthetic-bangumi', 'fixture/AniTrace/0.1', transport=httpx.MockTransport(handle))
    return calls


def auto(case):
    response = case[1].post('/api/v1/media/auto-link', json={})
    assert response.status_code == 202, response.text
    key = response.json()['id']
    case[0].state.media.executor.submit(lambda: None).result(timeout=15)
    job = case[1].get('/api/v1/media/auto-link/' + key).json()
    assert job['state'] == 'succeeded', job
    return job['preview']


@pytest.mark.parametrize('start', [1, 13])
def test_unique_full_episode_dates_link_specific_season_range_and_preserve_history(media_app, start):
    app, client, fixture, work = media_app
    calls = matching_case(media_app, start=start)
    resource = {'source_url': 'https://example.org/keep', 'note': '人工来源保留'}
    client.put(f'/api/v1/works/{work}/resource', json=resource)
    result = auto(media_app)
    assert result['linked'] == 1 and result['items'][0]['linked'] is True
    binding = detail(media_app)['bindings'][0]
    assert (binding['emby_item_id'], binding['season_number'], binding['episode_start'], binding['episode_end']) == ('s1', 1, start, start + 2)
    assert detail(media_app)['resource']['note'] == resource['note']
    assert detail(media_app)['collection']['status'] == 'watching'
    assert detail(media_app)['media']['state'] == 'present'
    # Only local media bindings, never a guessed chapter/watch-history mapping.
    assert client.get(f'/api/v1/works/{work}/emby-watch-mappings').json() == []
    assert client.get('/api/v1/timeline').json()['total'] == 0
    assert all(r.method == 'GET' for r in fixture.requests + calls)
    count = len(calls)
    assert auto(media_app)['items'] == []
    assert len(calls) == count
    assert scan(media_app)['media_summary']['present_targets'] == 1


@pytest.mark.parametrize('fault', ['date', 'duplicate', 'special', 'merged', 'tmdb', 'name'])
def test_weak_or_ambiguous_evidence_never_auto_links(media_app, fault):
    matching_case(media_app)
    fixture = media_app[2]
    if fault == 'date': fixture.rows['ep2']['PremiereDate'] = '2009-01-01T00:00:00Z'
    elif fault == 'duplicate': fixture.rows['copy'] = dict(fixture.rows['ep2'], Id='copy')
    elif fault == 'special':
        fixture.rows['s1']['IndexNumber'] = 0
        for key in ['ep1', 'ep2', 'ep3']: fixture.rows[key]['ParentIndexNumber'] = 0
    elif fault == 'merged': fixture.rows['ep1']['IndexNumberEnd'] = 2
    elif fault == 'tmdb': fixture.rows['series']['ProviderIds'] = {}
    else: fixture.rows['series']['Name'] = '同名续作 第二季'
    result = auto(media_app)
    assert result['linked'] == 0 and detail(media_app)['bindings'] == []
    assert detail(media_app)['media']['state'] == 'unlinked'


def test_movie_type_name_and_date_are_required(media_app):
    matching_case(media_app, movie=True)
    assert auto(media_app)['linked'] == 1
    assert detail(media_app)['bindings'][0]['kind'] == 'movie'


def test_original_title_can_match_a_different_display_translation(media_app):
    matching_case(media_app)
    fixture = media_app[2]
    fixture.rows['series']['Name'] = '龍與虎（合成驗收）'
    fixture.rows['series']['OriginalTitle'] = 'Toradora fixture'
    assert auto(media_app)['linked'] == 1
    assert all('SearchTerm' not in r.url.params for r in fixture.requests)


def test_real_shape_short_title_zero_count_and_opt_in_metadata(media_app):
    matching_case(media_app)
    app, _, fixture, work_id = media_app
    with app.state.database.sessions.begin() as session:
        session.get(Work, work_id).name_cn = '龙与虎'
    fixture.rows['series'].update(Name='龙与虎', OriginalTitle='Toradora fixture')

    def handle(request):
        response = fixture.handle(request)
        if request.url.path != '/emby/Items':
            return response
        page = response.json()
        if 0 < len(request.url.params.get('SearchTerm', '')) < 4:
            page['TotalRecordCount'] = 0
        fields = request.url.params['Fields'].split(',')
        page['Items'] = [{k: v for k, v in row.items() if k not in {'OriginalTitle', 'PremiereDate'} or k in fields}
                         for row in page['Items']]
        return httpx.Response(200, json=page)

    app.state.media.provider.close()
    app.state.media.provider = Emby('http://fixture.invalid', 'synthetic-emby', transport=httpx.MockTransport(handle))
    assert auto(media_app)['linked'] == 1
    binding, = detail(media_app)['bindings']
    assert (binding['season_number'], binding['episode_start'], binding['episode_end']) == (1, 1, 3)
    searches = [r for r in fixture.requests if r.url.params.get('SearchTerm') == '龙与虎']
    assert searches == []


@pytest.mark.parametrize('fault', ['missing_date', 'wrong_date', 'duplicate'])
def test_movie_without_unique_matching_date_remains_manual(media_app, fault):
    matching_case(media_app, movie=True)
    fixture = media_app[2]
    if fault == 'missing_date': fixture.rows['movie'].pop('PremiereDate')
    elif fault == 'wrong_date': fixture.rows['movie']['PremiereDate'] = '2009-01-01T00:00:00Z'
    else: fixture.rows['movie-copy'] = dict(fixture.rows['movie'], Id='movie-copy')
    assert auto(media_app)['linked'] == 0
    assert detail(media_app)['bindings'] == []


def add_other_work(app, *, name='另一部', key=None):
    from uuid import uuid4
    with app.state.database.sessions.begin() as session:
        subject = session.scalar(select(Work.bangumi_subject_id).order_by(Work.bangumi_subject_id.desc())) + 1
        key = key or str(uuid4())
        session.add(Work(id=key, bangumi_subject_id=subject, name=name, name_cn=name, summary='',
            image_url=None, metadata_checked_at='2026-10-29T00:00:00Z', created_at='2026-10-29T00:00:00Z'))
        session.flush()
        session.add(CollectionSnapshot(work_id=key, present=True, status='completed', revision=0, missing_runs=0))
    return key


def test_auto_link_respects_another_works_existing_range(media_app):
    app, _, _, _ = media_app
    matching_case(media_app)
    other = add_other_work(app)
    with app.state.database.sessions.begin() as session:
        session.add(MediaBinding(id='7a159d80-58cd-4eab-9fbc-8c918c6c12d8', work_id=other, kind='season',
            emby_server_id='server-A', emby_item_id='s1', tmdb_id='123', season_number=1,
            episode_start=2, episode_end=5, confirmed_at='2026-10-29T00:00:00Z'))
    result = auto(media_app)
    assert result['linked'] == 0
    assert result['items'][0]['error_code'] == 'RANGE_CONFLICT'
    assert detail(media_app)['bindings'] == []


def test_one_job_checks_the_complete_library_without_collection_searches(media_app):
    app, client, fixture, _ = media_app
    matching_case(media_app)
    for index in range(24):
        add_other_work(app, name=f'库外作品 {index}')
    result = auto(media_app)
    assert result['linked'] == 1 and len(result['items']) == 1
    assert all('SearchTerm' not in r.url.params for r in fixture.requests)
    latest = client.get('/api/v1/media/auto-link').json()['job']
    assert latest['state'] == 'succeeded' and latest['media_scanned'] == latest['media_total'] == 2
    assert latest['works_total'] == latest['works_checked'] == 1


def test_more_than_twelve_matches_and_manual_choices_complete_without_user_batches(media_app):
    app, client, fixture, _ = media_app
    for index in range(24):
        add_other_work(app, name=f'现有资源 {index}')
        fixture.rows[f'movie-{index}'] = item(f'movie-{index}', 'Movie', ProviderIds={'Tmdb': str(1000 + index)})
        fixture.rows[f'movie-{index}']['Name'] = f'现有资源 {index}'
    result = auto(media_app)
    assert len(result['items']) == 24 and result['remaining'] == 0 and result['next_after'] is None
    assert all('SearchTerm' not in r.url.params for r in fixture.requests)
    choices = [{'work_id': row['work_id'], 'item_id': row['candidates'][0]['item_id']} for row in result['items']]
    applied = client.post(f"/api/v1/media/link-previews/{result['preview_id']}/apply", json={'choices': choices})
    assert applied.status_code == 200 and applied.json() == {'linked': 24}
    latest = client.get('/api/v1/media/auto-link').json()['job']
    assert all(row['linked'] for row in latest['preview']['items'])
    assert client.get('/api/v1/timeline').json()['total'] == 0


def test_inventory_uses_two_bulk_passes_and_does_not_read_unmatched_series(media_app):
    _, _, fixture, _ = media_app
    matching_case(media_app)
    for index in range(220):
        fixture.rows[f'other-{index}'] = item(f'other-{index}', 'Series', ProviderIds={'Tmdb': str(1000 + index)})
    result = auto(media_app)
    assert result['linked'] == 1
    pages = [r for r in fixture.requests if r.url.params.get('ParentId') == 'library'
        and r.url.params.get('IncludeItemTypes') == 'Movie,Series']
    assert [int(r.url.params['StartIndex']) for r in pages] == [0, 100, 200, 0, 100, 200]
    season_reads = [r for r in fixture.requests if r.url.params.get('IncludeItemTypes') == 'Season']
    assert all(r.url.params.get('ParentId') == 'series' for r in season_reads)


def test_repeated_start_reuses_background_job_and_latest_read_survives_page_refresh(media_app):
    import threading
    app, client, fixture, _ = media_app
    matching_case(media_app)
    fixture.block, fixture.release = threading.Event(), threading.Event()
    first = client.post('/api/v1/media/auto-link', json={})
    assert first.status_code == 202
    try:
        assert fixture.block.wait(5)
        second = client.post('/api/v1/media/auto-link', json={})
        current = client.get('/api/v1/media/auto-link').json()['job']
        assert first.json()['id'] == second.json()['id'] == current['id']
        assert current['state'] == 'running' and current['works_total'] == 1
        assert app.state.media.enqueue_sync() != current['id']
    finally:
        fixture.release.set()
    app.state.media.executor.submit(lambda: None).result(timeout=10)
    assert client.get('/api/v1/media/auto-link').json()['job']['state'] == 'succeeded'


def test_partial_inventory_failure_never_publishes_a_unique_match(media_app):
    app, client, fixture, _ = media_app
    matching_case(media_app)
    fixture.rows.update({f'other-{i}': item(f'other-{i}', 'Series') for i in range(100)})
    fixture.page_failure = True
    response = client.post('/api/v1/media/auto-link', json={})
    app.state.media.executor.submit(lambda: None).result(timeout=10)
    job = client.get('/api/v1/media/auto-link/' + response.json()['id']).json()
    assert job['state'] == 'failed' and job['preview'] is None and job['media_total'] is None
    assert detail(media_app)['bindings'] == []


def test_restart_reports_interruption_without_losing_persisted_progress(media_app):
    from uuid import uuid4
    from app.db.models import Operation
    from app.services.lifecycle import recover_startup
    app, client, _, _ = media_app
    key = str(uuid4())
    with app.state.database.sessions.begin() as session:
        session.add(Operation(id=key, kind='emby_sync', state='running', created_at='2026-10-29T00:00:00Z',
            result_body=dict(type='media_link', phase='verifying', media_total=243, media_scanned=243,
                works_total=30, works_checked=15, preview=None)))
    recover_startup(app.state.database, app.state.settings)
    job = client.get('/api/v1/media/auto-link/' + key).json()
    assert job['state'] == 'failed' and job['error']['code'] == 'SYNC_INTERRUPTED'
    assert job['media_scanned'] == 243 and job['works_checked'] == 15
    assert detail(media_app)['bindings'] == []


@pytest.mark.parametrize('change', ['collection', 'manual_binding'])
def test_background_scan_rechecks_local_changes_before_committing(media_app, change):
    import threading
    from uuid import uuid4
    app, client, fixture, work = media_app
    matching_case(media_app)
    fixture.block, fixture.release = threading.Event(), threading.Event()
    response = client.post('/api/v1/media/auto-link', json={})
    try:
        assert fixture.block.wait(5)
        with app.state.database.sessions.begin() as session:
            if change == 'collection':
                row = session.get(CollectionSnapshot, work)
                row.present, row.status = False, None
            else:
                session.add(MediaBinding(id=str(uuid4()), work_id=work, kind='movie', emby_server_id='server-A',
                    emby_item_id='movie', tmdb_id='321', confirmed_at='2026-10-29T00:00:00Z'))
    finally:
        fixture.release.set()
    app.state.media.executor.submit(lambda: None).result(timeout=10)
    job = client.get('/api/v1/media/auto-link/' + response.json()['id']).json()
    assert job['state'] == 'failed' and job['error']['code'] == 'PREVIEW_STALE'
    with app.state.database.sessions() as session:
        bindings = list(session.scalars(select(MediaBinding).where(MediaBinding.work_id == work)))
        assert [row.emby_item_id for row in bindings] == ([] if change == 'collection' else ['movie'])


def test_provider_budget_stops_pagination_without_writes(media_app):
    provider = media_app[0].state.media.require_provider()
    with pytest.raises(EmbyError) as error:
        with provider.budget(attempts=1):
            provider.server()
            provider.libraries()
    assert error.value.code == 'BUDGET_EXCEEDED'
    assert all(request.method == 'GET' for request in media_app[2].requests)


def test_manual_batch_choices_are_revalidated_idempotent_and_never_overwrite(media_app):
    app, client, fixture, work = media_app
    matching_case(media_app)
    fixture.rows['ep2']['PremiereDate'] = '2009-01-01'
    preview = auto(media_app)
    assert preview['linked'] == 0
    path = f"/api/v1/media/link-previews/{preview['preview_id']}/apply"
    body = {'choices': [{'work_id': work, 'item_id': 's1'}]}
    assert client.post(path, json={'choices': [{'work_id': work, 'item_id': 'movie'}]}).status_code == 422
    assert client.post(path, json=body).json() == {'linked': 1}
    before = len(fixture.requests)
    assert client.post(path, json=body).json() == {'linked': 1}
    assert len(fixture.requests) == before
    assert client.post(path, json={'choices': [{'work_id': work, 'item_id': 's2'}]}).status_code == 409
    assert auto(media_app)['items'] == []


@pytest.mark.parametrize('fault', ['server', 'tmdb', 'manual', 'collection', 'expiry', 'restart', 'failure'])
def test_changed_preview_preserves_data(media_app, fault):
    app, client, fixture, work = media_app
    matching_case(media_app)
    fixture.rows['ep2']['PremiereDate'] = '2009-01-01'
    preview = auto(media_app)
    key = preview['preview_id']
    if fault == 'server': fixture.server_id = 'server-B'
    elif fault == 'tmdb': fixture.rows['series']['ProviderIds']['Tmdb'] = '999'
    elif fault == 'manual': bind(media_app, ('movie', None, None))
    elif fault == 'collection':
        with app.state.database.sessions.begin() as s:
            row = s.get(CollectionSnapshot, work); row.present, row.status = False, None
    elif fault == 'expiry': app.state.media.link_previews[key]['expires'] = 0
    elif fault == 'restart': app.state.media.link_previews.clear()
    else: fixture.failure = 503
    before = detail(media_app)['bindings']
    response = client.post(f'/api/v1/media/link-previews/{key}/apply', json={'choices': [{'work_id': work, 'item_id': 's1'}]})
    assert response.status_code in {409, 502}, response.text
    assert detail(media_app)['bindings'] == before


def test_zero_binding_refresh_explains_skipped_works_and_logs_only_safe_fields(media_app, caplog):
    caplog.set_level('INFO', logger='uvicorn.error.anitrace.emby')
    result = scan(media_app)
    assert result['media_summary'] == dict(checked_targets=0, present_targets=0, absent_targets=0, unknown_targets=0, unlinked_works=1)
    assert 'sync_start' in caplog.text and 'sync_targets' in caplog.text and 'sync_finish' in caplog.text
    assert result['id'] in caplog.text
    assert 'synthetic-emby' not in caplog.text and 'http://' not in caplog.text


def test_unmapped_history_is_not_a_successful_empty_scan(media_app):
    app, client, fixture, _ = media_app
    settings = replace(app.state.emby_watching.settings, emby_watch_server_id='server-A', emby_watch_user_id='user-A')
    app.state.emby_watching.settings = settings
    before = len(fixture.requests)
    result = client.post('/api/v1/history/imports', json={'source': 'emby', 'mode': 'preview'})
    assert result.status_code == 409 and result.json()['error']['code'] == 'MAPPING_REQUIRED'
    assert client.get('/api/v1/emby/watching').json()['mapped_media'] == 0
    assert len(fixture.requests) == before


def test_auto_link_requires_authentication_and_strict_input(media_app):
    _, client, _, _ = media_app
    assert client.post('/api/v1/media/auto-link', json={}, headers={'Authorization': ''}).status_code == 401
    assert client.post('/api/v1/media/auto-link', json={'after': 'invalid'}).status_code == 422


def test_movie_cannot_use_tv_family_suffix_to_claim_another_movie(media_app):
    matching_case(media_app, movie=True)
    def handle(request):
        assert request.method == 'GET' and request.url.path == '/v0/subjects/123456'
        return httpx.Response(200, json={'id':123456,'type':2,'name':'Toradora fixture The Final Season',
            'name_cn':'龙与虎（合成验收） 最终季','date':'2008-10-02','platform':'剧场版'})
    media_app[0].state.collections.provider.close()
    media_app[0].state.collections.provider = Bangumi('synthetic','fixture/AniTrace/0.3',transport=httpx.MockTransport(handle))
    assert auto(media_app)['linked'] == 0


def test_confirmed_tmdb_movie_finds_different_translation_without_bangumi(media_app):
    app, _, fixture, work_id = media_app
    fixture.rows['movie'].update(Name='Unrelated translation', ProviderIds={'Tmdb': '884411'})
    with app.state.database.sessions.begin() as session:
        session.get(Work, work_id).tmdb_override = 'https://www.themoviedb.org/movie/884411'
    assert auto(media_app)['linked'] == 1
    assert detail(media_app)['bindings'][0]['emby_item_id'] == 'movie'


def test_missing_date_does_not_hide_independently_identified_actual_media(media_app):
    matching_case(media_app)
    media_app[2].rows['ep2'].pop('PremiereDate')
    assert auto(media_app)['linked'] == 1
