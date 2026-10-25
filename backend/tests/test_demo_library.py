import sqlite3
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.schemas import Media, MediaBinding
from app.cli import initialize_demo
from app.demo import create_demo_app
from app.main import create_app
from app.providers import demo_library
from app.providers.demo import DEMO_WORK_ID
from app.services.work_links import build_work_links


@pytest.fixture
def library_client(database_path):
    initialize_demo(database_path, include_catalog=True)
    with TestClient(create_demo_app(database_path), base_url='http://127.0.0.1:8000',
                    client=('127.0.0.1', 50000), headers={'X-AniTrace-Demo': '1'}) as client:
        yield client


def test_public_catalog_is_explicit_and_seeding_preserves_resource(client, database_path):
    assert client.get('/api/v1/demo/catalog').json()['total'] == 0
    url = f'/api/v1/works/{DEMO_WORK_ID}/resource'
    assert client.put(url, json={'source_url': 'https://example.com/keep', 'note': 'Keep this'}).status_code == 200
    before = client.get(f'/api/v1/works/{DEMO_WORK_ID}').json()['resource']
    initialize_demo(database_path, include_catalog=True)
    initialize_demo(database_path, include_catalog=True)
    assert client.get(url.replace('/resource', '')).json()['resource'] == before
    with sqlite3.connect(database_path) as db:
        assert db.execute('SELECT count(*) FROM works').fetchone()[0] == 22
        assert db.execute('SELECT count(*) FROM collection_snapshots').fetchone()[0] == 21


def test_catalog_pagination_filters_and_search(library_client):
    get = library_client.get
    first = get('/api/v1/demo/catalog?status=watching&limit=3').json()
    second = get('/api/v1/demo/catalog?status=watching&limit=3&offset=3').json()
    assert first['total'] == second['total'] == 12
    assert len(first['items']) == len(second['items']) == 3
    assert not {row['id'] for row in first['items']} & {row['id'] for row in second['items']}
    absent = get('/api/v1/demo/catalog?status=watching&media=absent').json()
    assert absent['total'] == 4
    assert all(row['media']['state'] == 'absent' and not row['media']['stale'] for row in absent['items'])
    for status, expected in [('wish', 5), ('completed', 2), ('on_hold', 0), ('dropped', 0)]:
        assert get('/api/v1/demo/catalog', params={'status': status}).json()['total'] == expected
    for term in ['芙莉莲', 'フリーレン']:
        result = get('/api/v1/demo/catalog', params={'q': term}).json()
        assert result['total'] == 1 and result['items'][0]['bangumi_subject_id'] == 400602
    assert get('/api/v1/demo/catalog?q=no-such-title').json()['total'] == 0
    detail = get(f"/api/v1/works/{first['items'][0]['id']}").json()
    assert detail['collection'] == first['items'][0]['collection']
    assert detail['links']['bangumi'] == 'https://bgm.tv/subject/400602'
    assert detail['links']['tmdb'][0]['url'] == 'https://www.themoviedb.org/tv/209867'
    assert detail['links']['emby'] == [] and detail['bindings'] == []
    assert get(f'/api/v1/works/{DEMO_WORK_ID}').json()['links']['bangumi'] is None


def test_stale_media_never_passes_known_filters(library_client, monkeypatch):
    original = demo_library.read_demo_work
    def stale(session, identity):
        work = original(session, identity)
        work.media.stale = True
        return work
    monkeypatch.setattr(demo_library, 'read_demo_work', stale)
    for media in ['present', 'absent']:
        assert library_client.get('/api/v1/demo/catalog', params={'media': media}).json()['total'] == 0
    assert library_client.get('/api/v1/demo/catalog').json()['total'] == 21


def test_recommendations_use_only_wishes_without_duplicates(library_client):
    result = library_client.get('/api/v1/demo/recommendations').json()
    assert len(result['items']) == 3
    assert len({work['id'] for work in result['items']}) == 3
    assert all(work['collection']['status'] == 'wish' for work in result['items'])


@pytest.mark.parametrize('query', ['limit=0', 'limit=101', 'offset=-1', 'media=unknown', 'status=invalid', 'q=' + 'x' * 201])
def test_invalid_catalog_parameters(library_client, query):
    assert library_client.get('/api/v1/demo/catalog?' + query).status_code == 422


def test_demo_routes_remain_local_and_absent_from_normal_app(library_client, database_path):
    for path in ['/api/v1/demo/catalog', '/api/v1/demo/recommendations']:
        assert library_client.get(path, headers={'X-AniTrace-Demo': '0'}).status_code == 403
    with TestClient(create_app(database_path)) as client:
        assert '/api/v1/demo/catalog' not in client.app.openapi()['paths']
        assert client.get('/api/v1/demo/catalog').status_code == 404
        assert client.put(f'/api/v1/demo/works/{DEMO_WORK_ID}/collection', json={'status': 'wish', 'expected_revision': 0}).status_code == 404


def test_demo_state_transition_add_conflict_and_restart(library_client, database_path):
    identity = demo_library.work_id(demo_library.catalog()[-1]['subject_id'])
    path = f'/api/v1/works/{identity}'
    write = f'/api/v1/demo/works/{identity}/collection'
    before = library_client.get(path).json()
    assert before['collection'] == {'present': False, 'status': None, 'revision': 0}
    for revision, status in enumerate(['wish', 'watching', 'completed', 'on_hold', 'dropped']):
        response = library_client.put(write, json={'status': status, 'expected_revision': revision})
        assert response.status_code == 200
        work = response.json()
        assert work['collection'] == {'present': True, 'status': status, 'revision': revision + 1}
        assert work['resource'] == before['resource']
        assert work['media'] == before['media']
        cards = library_client.get('/api/v1/demo/catalog', params={'status': status}).json()['items']
        assert identity in {card['id'] for card in cards}
        if status != 'wish':
            assert identity not in {card['id'] for card in library_client.get('/api/v1/demo/recommendations').json()['items']}
    conflict = library_client.put(write, json={'status': 'wish', 'expected_revision': 0})
    assert conflict.status_code == 409
    assert library_client.get(path).json()['collection']['status'] == 'dropped'
    initialize_demo(database_path, include_catalog=True)
    with TestClient(create_demo_app(database_path), base_url='http://127.0.0.1:8000',
                    client=('127.0.0.1', 50000), headers={'X-AniTrace-Demo': '1'}) as restarted:
        assert restarted.get(path).json()['collection'] == {'present': True, 'status': 'dropped', 'revision': 5}


@pytest.mark.parametrize('payload', [
    {'status': 'invalid', 'expected_revision': 0}, {'status': None, 'expected_revision': 0},
    {'status': 'wish', 'expected_revision': -1}, {'status': 'wish', 'expected_revision': 0, 'rating': 10},
])
def test_demo_collection_validation_preserves_state(library_client, payload):
    identity = demo_library.work_id(400602)
    before = library_client.get(f'/api/v1/works/{identity}').json()['collection']
    assert library_client.put(f'/api/v1/demo/works/{identity}/collection', json=payload).status_code == 422
    assert library_client.get(f'/api/v1/works/{identity}').json()['collection'] == before


def test_demo_collection_unknown_and_unauthorized(library_client):
    payload = {'status': 'wish', 'expected_revision': 0}
    assert library_client.put(f'/api/v1/demo/works/{uuid4()}/collection', json=payload).status_code == 404
    assert library_client.put(f'/api/v1/demo/works/{DEMO_WORK_ID}/collection', json=payload,
                              headers={'X-AniTrace-Demo': '0'}).status_code == 403


def binding(**changes):
    return MediaBinding(id=uuid4(), kind=changes.pop('kind', 'season'), emby_server_id='example-server',
                        emby_item_id='example-item', tmdb_id=changes.pop('tmdb_id', '123'),
                        season_number=changes.pop('season_number', 2), episode_start=None, episode_end=None,
                        confirmed_at='2026-10-25T00:00:00Z', **changes)


def test_links_use_confirmed_kind_and_season_and_safe_media_state():
    season, movie = binding(), binding(kind='movie', season_number=None)
    media = Media(state='present', checked_at=None, last_known_state=None, stale=False)
    urls = {str(season.id): 'https://emby.example/web/index.html#!/item?id=example-item'}
    links = build_work_links(123, [season, movie], media, urls)
    assert [link.url for link in links.tmdb] == ['https://www.themoviedb.org/tv/123/season/2', 'https://www.themoviedb.org/movie/123']
    assert len(links.emby) == 1
    media.stale = True
    assert build_work_links(123, [season], media, urls).emby == []
    media.stale = False
    media.state = 'unknown'
    assert build_work_links(123, [season], media, urls).emby == []
    assert build_work_links(123, [binding(tmdb_id='bad'), binding(season_number=None), binding(season_number=-1)], media).tmdb == []


@pytest.mark.parametrize('url', ['javascript:alert(1)', 'https://user:pass@example.com/item',
                                'https://example.com/item?api_key=not-a-real-secret',
                                'https://example.com/web#!/item?Access_Token=not-a-real-secret'])
def test_emby_links_never_embed_credentials(url):
    target = binding()
    media = Media(state='present', checked_at=None, last_known_state=None, stale=False)
    assert build_work_links(123, [target], media, {str(target.id): url}).emby == []
