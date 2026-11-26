"""Series, TMDB seasons and Bangumi cours are distinct identity levels."""
from dataclasses import replace
from datetime import date, timedelta
from types import SimpleNamespace

import httpx
import pytest

from app.db.models import Work
from app.providers.bangumi import Bangumi
from app.providers.emby import Item
from app.services.media_matching import episode_range, normalized_name, search_names
from test_emby import media_app, item, bind, detail
from test_media_matching import add_other_work, auto


@pytest.mark.parametrize('suffix', [' 第二季', ' Season 2', ' 2nd Season', ' 第三季 Part.2',
    ' Season 3 Part.2', ' 最终季', ' The Final Season Part.2',
    ' 最终季 完结篇 后篇', ' The Final Season 完結編 後編'])
def test_composite_season_names_keep_original_and_reach_series(suffix):
    title = '合成系列' + suffix
    names = search_names(SimpleNamespace(name=title, name_cn=''))
    assert title in names
    assert '合成系列' in names


def test_title_punctuation_does_not_hide_an_exact_identity():
    assert normalized_name('合成系列 完结篇（前篇）') == normalized_name('合成系列 完结篇 前篇')
    assert normalized_name('合成系列 中学') != normalized_name('合成系列')


def episode_rows(count=3):
    return [Item.model_validate(item(f'e{i}', 'Episode', ParentIndexNumber=2, IndexNumber=i+1,
        PremiereDate=str(date(2017, 4, 1)+timedelta(days=7*i)))) for i in range(count)]


def chapters(start=26, count=3):
    return [dict(episode_type=0, sort=start+i, air_date=str(date(2017, 4, 1)+timedelta(days=7*i))) for i in range(count)]


def test_absolute_bangumi_numbers_match_local_tmdb_season_numbers():
    assert episode_range(chapters(), episode_rows(), 2) == (1, 3)


@pytest.mark.parametrize('sorts', [[26,28,29], [26,26,27], [26,27.5,28], [0,1,2]])
def test_invalid_bangumi_regular_sequence_stays_unconfirmed(sorts):
    rows = chapters()
    for row, number in zip(rows, sorts):
        row['sort'] = number
    assert episode_range(rows, episode_rows(), 2) is None


def multiseason(case, *, single=False):
    app, client, fixture, base = case
    with app.state.database.sessions.begin() as s:
        w = s.get(Work, base)
        w.name = w.name_cn = '合成系列'
        w.air_date = '2013-04-01'
    fixture.rows['series']['Name'] = '合成系列'
    fixture.rows['ep1']['PremiereDate'] = '2013-04-01T00:00:00Z'
    assert bind(case, ('s1',1,1)).status_code == 200
    original = detail(case)['bindings']
    specs = [('合成系列 第二季',2,26,0,3), ('合成系列 第三季',3,38,100,3),
        ('合成系列 第三季 Part.2',3,50,121,3), ('合成系列 The Final Season Part.2',4,76,200,3)]
    if single:
        specs = [('合成系列 完结篇 前篇',5,1,300,1)]
    works, subjects = {}, {}
    for title, season, start, offset, count in specs:
        key = add_other_work(app, name=title)
        works[title] = key
        with app.state.database.sessions() as s:
            sid = s.get(Work, key).bangumi_subject_id
        first = 1 if offset != 121 else 4
        fixture.rows[f's{season}'] = item(f's{season}', 'Season', SeriesId='series', IndexNumber=season)
        for i in range(count):
            fixture.rows[f'ep-{offset}-{i}'] = item(f'ep-{offset}-{i}', 'Episode', SeasonId=f's{season}',
                ParentIndexNumber=season, IndexNumber=first+i,
                PremiereDate=str(date(2017,4,1)+timedelta(days=offset+7*i)))
        subjects[sid] = (title,start,offset,count)
    if single:
        fixture.rows['series']['Name'] = '合成系列 完结篇（前篇）'
        fixture.rows.pop('s1')
        fixture.rows.pop('s2')
        fixture.rows.pop('ep1')
    def handle(request):
        assert request.method == 'GET'
        if request.url.path.startswith('/v0/subjects/'):
            sid = int(request.url.path.rsplit('/',1)[1])
            title,start,offset,count = subjects[sid]
            return httpx.Response(200,json={'id':sid,'type':2,'name':title,'name_cn':title,
                'date':str(date(2017,4,1)+timedelta(days=offset)), 'platform':'TV'})
        assert request.url.path == '/v0/episodes'
        sid = int(request.url.params['subject_id'])
        title,start,offset,count = subjects[sid]
        return httpx.Response(200,json={'total':count,'offset':0,'limit':100,'data':[
            {'id':sid*100+i,'subject_id':sid,'type':0,'sort':start+i,'name':f'正篇 {i}',
             'airdate':str(date(2017,4,1)+timedelta(days=offset+7*i))} for i in range(count)]})
    app.state.collections.settings = replace(app.state.collections.settings,bangumi_token='synthetic')
    app.state.media.settings = replace(app.state.media.settings,bangumi_token='synthetic')
    app.state.collections.provider = Bangumi('synthetic','fixture/AniTrace/0.3',transport=httpx.MockTransport(handle))
    return works, original


def test_bound_first_season_does_not_hide_other_seasons_or_split_cours(media_app):
    works, original = multiseason(media_app)
    result = auto(media_app)
    assert result['linked'] == 4
    expected = [(2,1,3), (3,1,3), (3,4,6), (4,1,3)]
    for key, range_ in zip(works.values(),expected):
        d = media_app[1].get(f'/api/v1/works/{key}').json()
        b, = d['bindings']
        assert (b['season_number'],b['episode_start'],b['episode_end']) == range_
    assert detail(media_app)['bindings'] == original
    assert auto(media_app)['items'] == []
    assert all('SearchTerm' not in r.url.params for r in media_app[2].requests)


def test_exact_single_episode_tv_entry_can_bind_its_own_season(media_app):
    multiseason(media_app, single=True)
    assert auto(media_app)['linked'] == 1


@pytest.mark.parametrize('fault', ['different_title','multiple_episodes','missing_date','special'])
def test_single_episode_needs_exact_title_and_complete_single_actual_medium(media_app,fault):
    multiseason(media_app,single=True)
    fixture = media_app[2]
    if fault == 'different_title':
        fixture.rows['series']['Name'] = '合成系列'
    elif fault == 'multiple_episodes':
        fixture.rows['extra'] = item('extra','Episode',SeasonId='s5',ParentIndexNumber=5,IndexNumber=2,PremiereDate='2018-02-01')
    elif fault == 'missing_date':
        fixture.rows['ep-300-0'].pop('PremiereDate')
    else:
        fixture.rows['s5']['IndexNumber'] = 0
        fixture.rows['ep-300-0']['ParentIndexNumber'] = 0
    assert auto(media_app)['linked'] == 0


def test_daily_discovery_links_only_the_cour_with_actual_media(media_app):
    works, saved = multiseason(media_app)
    fixture = media_app[2]
    second_cour = fixture.rows['ep-121-0']
    for key in list(fixture.rows):
        if key.startswith('ep-') and key != 'ep-100-0':
            del fixture.rows[key]
    assert auto(media_app)['linked'] == 1
    first = works['合成系列 第三季']
    second = works['合成系列 第三季 Part.2']
    def result(key):
        return media_app[1].get(f'/api/v1/works/{key}').json()
    assert result(first)['media']['state'] == 'present'
    assert result(second)['bindings'] == []
    assert result(works['合成系列 第二季'])['bindings'] == []
    fixture.rows['ep-121-0'] = second_cour
    assert auto(media_app)['linked'] == 1
    assert result(second)['media']['state'] == 'present'
    assert detail(media_app)['bindings'] == saved


def test_shared_tmdb_id_survives_different_emby_translation_without_merging_seasons(media_app):
    works, original = multiseason(media_app)
    app, _, fixture, _ = media_app
    fixture.rows['series']['Name'] = 'A different localized title'
    with app.state.database.sessions.begin() as db:
        for work_id in works.values():
            db.get(Work, work_id).tmdb_override = 'https://www.themoviedb.org/tv/123'
    result = auto(media_app)
    assert result['linked'] == 4
    for work_id, bounds in zip(works.values(), [(2,1,3), (3,1,3), (3,4,6), (4,1,3)]):
        binding, = media_app[1].get(f'/api/v1/works/{work_id}').json()['bindings']
        assert (binding['season_number'], binding['episode_start'], binding['episode_end']) == bounds
    assert detail(media_app)['bindings'] == original
