"""Synthetic IDs with response shapes observed during authorized read-only testing."""
import httpx
import pytest

from app.providers.emby import Emby, EmbyError, Item
from test_emby import ServerFixture, bind, detail, media_app, scan


def test_short_search_without_count_reads_to_empty_page():
    offsets = []

    def handle(request):
        assert request.method == 'GET'
        offset = int(request.url.params['StartIndex'])
        offsets.append(offset)
        rows = [{'Id': f'item-{index}', 'Type': 'Series'} for index in range(offset, min(offset + 100, 102))]
        return httpx.Response(200, json={'Items': rows, 'TotalRecordCount': 0})

    with httpx.MockTransport(handle) as transport:
        provider = Emby('http://fixture.invalid', 'synthetic', transport=transport)
        try:
            rows = provider.search(['library'], '龙与虎')
            assert len(rows) == 102 and len({row.Id for row in rows}) == 102
            # A short nonempty page is insufficient evidence of exhaustion.
            assert offsets == [0, 100, 102]
        finally:
            provider.close()


@pytest.mark.parametrize('fault', ['duplicate', 'changed_count', 'failure', 'identity'])
def test_uncounted_short_search_rejects_partial_or_inconsistent_results(fault):
    def handle(request):
        offset = int(request.url.params['StartIndex'])
        if offset and fault == 'failure':
            return httpx.Response(503)
        if offset and fault == 'changed_count':
            return httpx.Response(200, json={'Items': [], 'TotalRecordCount': 1})
        row = {'Id': 'series' if not offset or fault == 'duplicate' else 'other', 'Type': 'Series',
               'ServerId': 'different' if offset and fault == 'identity' else 'expected'}
        return httpx.Response(200, json={'Items': [row], 'TotalRecordCount': 0})

    provider = Emby('http://fixture.invalid', 'synthetic', transport=httpx.MockTransport(handle))
    provider.server_id = 'expected'
    try:
        with pytest.raises(EmbyError) as failure:
            provider.search(['library'], '龙与虎')
        expected = {'duplicate': 'INCONSISTENT_SCAN', 'changed_count': 'INCONSISTENT_SCAN',
                    'failure': 'UPSTREAM_UNAVAILABLE', 'identity': 'IDENTITY_CHANGED'}
        assert failure.value.code == expected[fault]
    finally:
        provider.close()


@pytest.mark.parametrize('params', [{'SearchTerm': '四字搜索'}, {'Ids': 'item'}, {}])
def test_zero_count_with_items_is_still_invalid_outside_short_search(params):
    provider = Emby('http://fixture.invalid', 'synthetic', transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json={'Items': [{'Id': 'item', 'Type': 'Series'}], 'TotalRecordCount': 0})))
    try:
        with pytest.raises(EmbyError) as failure:
            provider.all_items(**params)
        assert failure.value.code == 'INCONSISTENT_SCAN'
    finally:
        provider.close()


def test_uncounted_short_search_is_bounded_by_request_budget():
    provider = Emby('http://fixture.invalid', 'synthetic', transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json={'Items': [{
            'Id': 'item-' + request.url.params['StartIndex'], 'Type': 'Series'}], 'TotalRecordCount': 0})))
    try:
        with provider.budget(seconds=10, attempts=3), pytest.raises(EmbyError) as failure:
            provider.search(['library'], '龙与虎')
        assert failure.value.code == 'BUDGET_EXCEEDED'
    finally:
        provider.close()


class LogicalLibraries(ServerFixture):
    def __init__(self):
        super().__init__()
        self.rows['s1']['ParentId'] = 'physical-directory'
        for row in self.rows.values():
            if row['Type'] in {'Movie', 'Episode'}:
                row.pop('LocationType')
                row['MediaSources'] = [{'Type': 'Default', 'Id': 'source-' + row['Id'], 'ItemId': row['Id'],
                    'Protocol': 'Http', 'Path': 'https://private.invalid/media?token=synthetic',
                    'RequiredHttpHeaders': {'Authorization': 'synthetic-private'}}]
        self.rows['outside-movie'] = dict(self.rows['movie'], Id='outside-movie')

    def handle(self, request):
        response = super().handle(request)
        if request.url.path.endswith('/Ancestors'):
            return httpx.Response(200, json=[{'Id': 'physical-directory', 'Type': 'Folder'}, {'Id': 'physical-root', 'Type': 'AggregateFolder'}])
        if request.url.path == '/emby/Items' and response.status_code == 200:
            page = response.json()
            if request.url.params.get('ParentId') == 'library':
                page['Items'] = [x for x in page['Items'] if not x['Id'].startswith('outside')]
                page['TotalRecordCount'] = len(page['Items'])
            if 'MediaSources' not in request.url.params.get('Fields', ''):
                page['Items'] = [{k: v for k, v in x.items() if k != 'MediaSources'} for x in page['Items']]
            return httpx.Response(200, json=page)
        return response


def test_logical_library_scope_uses_exact_identity_and_ignores_physical_parent(media_app):
    app, client, old, key = media_app
    old_provider = app.state.media.provider
    fixture = LogicalLibraries()
    app.state.media.provider = fixture.provider()
    old_provider.close()
    assert client.get('/api/v1/media/candidates', params={'work_id': key}).status_code == 200
    assert client.get('/api/v1/media/series/series/seasons').status_code == 200
    assert bind(media_app, ('s1', 1, 12)).status_code == 200
    assert scan(media_app)['state'] == 'succeeded'
    result = detail(media_app)
    assert result['media']['state'] == 'present'
    assert result['bindings'][0]['tmdb_id'] == '123'
    assert 'private.invalid' not in str(result) and 'synthetic-private' not in str(result)
    before = result['bindings']
    assert bind(media_app, ('outside-movie', None, None)).status_code == 502
    assert detail(media_app)['bindings'] == before
    # Exact ID and type membership, never a same-name confirmation.
    scoped = [x for x in fixture.requests if x.url.params.get('ParentId') == 'library']
    assert scoped and all('Ids' not in x.url.params for x in scoped)
    episode_requests = [x for x in fixture.requests if x.url.params.get('IncludeItemTypes') == 'Episode']
    assert episode_requests and all('MediaSources' in x.url.params['Fields'] for x in episode_requests)


@pytest.mark.parametrize('sources, expected', [
    ([{'Type': 'Default', 'Id': 'source', 'Protocol': 'File'}], True),
    ([{'Type': 'Default', 'Id': 'source', 'Protocol': 'Http'}], True),
    ([{'Type': 'Placeholder', 'Id': 'source', 'Protocol': 'File'}], False),
    ([{'Type': 'Grouping', 'Id': 'source', 'Protocol': 'File'}], None),
    ([{'Type': 'Default', 'Id': 'source', 'Protocol': 'Unknown'}], None),
    ([{'Type': 'Default', 'Protocol': 'File'}], None),
    ([{'Type': 'Default', 'Id': 'source', 'Protocol': 'File', 'ItemId': 'different'}], None),
    ([], None),
])
def test_explicit_media_source_evidence_without_legacy_location(sources, expected):
    row = Item.model_validate({'Id': 'episode', 'Type': 'Episode', 'MediaSources': sources})
    assert row.actual is expected
    if expected is True:
        virtual = Item.model_validate({'Id': 'episode', 'Type': 'Episode', 'LocationType': 'Virtual', 'MediaSources': sources})
        assert virtual.actual is False


def test_media_source_paths_and_headers_never_enter_internal_item():
    row = Item.model_validate({'Id': 'episode', 'Type': 'Episode', 'MediaSources': [{
        'Type': 'Default', 'Id': 'source', 'Protocol': 'Http', 'Path': 'https://private.invalid/?token=synthetic',
        'RequiredHttpHeaders': {'Authorization': 'synthetic-private'}, 'DirectStreamUrl': 'private'}]})
    assert row.actual is True
    value = str(row.model_dump())
    assert 'private' not in value and 'Path' not in value and 'RequiredHttpHeaders' not in value


def test_season_series_cycle_is_rejected_without_recursing(media_app):
    app, _, _, _ = media_app
    fixture = LogicalLibraries()
    fixture.rows['s1']['SeriesId'] = 's1'
    app.state.media.provider.close()
    app.state.media.provider = fixture.provider()
    assert bind(media_app, ('s1', None, None)).status_code == 502
    assert len(fixture.requests) < 10
