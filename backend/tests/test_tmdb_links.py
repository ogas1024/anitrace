import pytest

from app.api.schemas import TmdbLinkInput
from app.db.models import Work
from app.providers.tmdb import BASE
from app.services.portability import export_database, import_document
from test_auth import ORIGIN, WORK_ID, login, password_hash, production, settings
from test_resource_authenticated import PATH, formal


def test_auto_correct_restore_and_portability(formal, production, tmp_path):
    with formal.app.state.database.sessions.begin() as session:
        session.get(Work, WORK_ID).bangumi_subject_id = 75702
    path = PATH + '/tmdb'
    assert formal.put(path, json={'url': None}).status_code == 401
    csrf = login(formal).json()['csrf_token']
    assert formal.put(path, json={'url': None}).status_code == 403
    headers = {'Origin': ORIGIN, 'X-CSRF-Token': csrf}
    auto = formal.get(PATH).json()['links']
    assert auto['tmdb_source'] == 'wikidata'
    assert auto['tmdb'] == [{'url': BASE + 'tv/54950', 'label': 'TMDB · 剧集'}]
    saved = formal.put(path, json={'url': BASE + 'tv/123-测试/season/0?language=zh-CN'}, headers=headers)
    assert saved.status_code == 200
    links = saved.json()
    assert links['tmdb'] == [{'url': BASE + 'tv/123/season/0', 'label': 'TMDB · 第 0 季'}]
    assert links['tmdb_source'] == 'manual'
    assert formal.put(path, json={'url': BASE + 'search?query=x'}, headers=headers).status_code == 422
    assert formal.get(PATH).json()['links'] == links
    doc = export_database(production.database_path)
    restored = tmp_path / 'tmdb-restored.sqlite3'
    import_document(doc, restored)
    assert export_database(restored)['works'][0]['tmdb_override'] == BASE + 'tv/123/season/0'
    assert formal.put(path, json={'url': None}, headers=headers).json() == auto
    assert 'tmdb_override' not in export_database(production.database_path)['works'][0]


@pytest.mark.parametrize('url', [
    'https://themoviedb.org.example/tv/123', BASE + 'movie/12/season/1',
    BASE + 'tv/1/season/2/episode/3', BASE + 'tv/0', BASE + 'tv/1\n',
])
def test_correction_requires_entry_url(url):
    with pytest.raises(ValueError):
        TmdbLinkInput(url=url)


def test_media_links_take_precedence_and_return_after_manual_reset():
    from app.api.schemas import Media, MediaBinding
    from app.services.work_links import build_work_links
    from uuid import uuid4

    media = Media(state='unknown', last_known_state=None, stale=True, checked_at=None)
    bindings = [MediaBinding(id=uuid4(), kind='season', emby_server_id='server', emby_item_id=None,
                             tmdb_id='125', season_number=season, episode_start=None, episode_end=None,
                             confirmed_at='2026-10-01T00:00:00Z') for season in (1, 2)]
    auto = build_work_links(75702, bindings, media)
    assert auto.tmdb_source == 'emby'
    assert [link.url for link in auto.tmdb] == [BASE + 'tv/125/season/1', BASE + 'tv/125/season/2']
    manual = build_work_links(75702, bindings, media, tmdb_override=BASE + 'movie/7')
    assert manual.tmdb_source == 'manual'
    assert [link.url for link in manual.tmdb] == [BASE + 'movie/7']
