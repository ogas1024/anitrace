"""Raw official v0 shaped fixtures, independent from application serializers."""
import json

import httpx
import pytest

from app.providers.bangumi import Bangumi, ProviderError


def slim(subject_id=101, **extra):
    return dict(id=subject_id, type=2, name=f'Fixture {subject_id}', name_cn=f'合成动画 {subject_id}',
                short_summary='简介', images={'large': 'https://lain.bgm.tv/pic/cover/l/example.jpg'},
                date='2026-01-01', score=8.2, rank=12, eps=12, volumes=0, collection_total=60, tags=[], **extra)


def collection(subject_id=101, status=3):
    return dict(subject_id=subject_id, subject_type=2, type=status, rate=9, tags=['keep'], comment='keep',
                ep_status=4, vol_status=0, private=True, updated_at='2026-01-01T00:00:00Z', subject=slim(subject_id))


def make(handler, **kwargs):
    return Bangumi('synthetic-secret', 'ogas/AniTrace/0.1.0', transport=httpx.MockTransport(handler), **kwargs)


def test_protocol_identity_pages_type_only_and_empty_204():
    requests = []
    def handler(request):
        requests.append(request)
        assert request.headers['Authorization'] == 'Bearer synthetic-secret'
        assert request.headers['User-Agent'] == 'ogas/AniTrace/0.1.0'
        assert request.url.host == 'api.bgm.tv'
        assert 'synthetic-secret' not in str(request.url)
        if request.url.path == '/v0/me':
            return httpx.Response(200, json={'id': 7, 'username': 'a/b', 'nickname': 'ignored'})
        if request.method in {'PATCH', 'POST'} and '/collections/' in request.url.path:
            assert json.loads(request.content) in [{'type': n} for n in range(1, 6)]
            return httpx.Response(204)  # Deliberately no JSON or content-type.
        if request.url.path.endswith('/collections'):
            assert dict(request.url.params) == {'subject_type': '2', 'limit': '50', 'offset': '50'}
            return httpx.Response(200, json={'data': [collection()], 'total': 51, 'limit': 50, 'offset': 50})
        return httpx.Response(200, json=collection())
    provider = make(handler)
    assert provider.me().id == 7
    assert provider.collections('a/b', 50).data[0].status == 'watching'
    assert '%2F' in str(requests[-1].url)
    assert provider.collection('a/b', 101).status == 'watching'
    for status in ['wish', 'completed', 'watching', 'on_hold', 'dropped']:
        provider.write(101, status, exists=True)
    provider.write(101, 'wish', exists=False)
    assert requests[-1].method == 'POST'
    provider.close()


def test_search_post_is_read_retry_and_cache_not_collection_write():
    calls = []
    def handler(request):
        calls.append(request)
        assert request.url.path == '/v0/search/subjects'
        assert json.loads(request.content) == {'keyword': 'test', 'sort': 'match', 'filter': {'type': [2]}}
        if len(calls) < 3:
            return httpx.Response(503)
        return httpx.Response(200, json={'total': 1, 'limit': 24, 'offset': 0, 'data': [slim()]})
    provider = make(handler, sleep=lambda _: None)
    assert provider.search('test', 24, 0).total == 1
    provider.search('test', 24, 0)
    assert len(calls) == 3
    provider.close()


@pytest.mark.parametrize('status,code', [(401, 'PROVIDER_AUTH_FAILED'), (403, 'PROVIDER_AUTH_FAILED'), (404, 'NOT_FOUND'), (400, 'UPSTREAM_REJECTED'), (302, 'UPSTREAM_UNAVAILABLE')])
def test_definite_failures_no_retry_or_redirect(status, code):
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(status, headers={'location': 'https://evil.example/steal'})
    provider = make(handler)
    with pytest.raises(ProviderError) as caught:
        provider.me()
    assert caught.value.code == code
    assert len(calls) == 1
    provider.close()


@pytest.mark.parametrize('retry_after', ['120', 'invalid', 'Thu, 01 Jan 2099 00:00:00 GMT'])
def test_shared_rate_limit_prevents_other_entrypoints(retry_after):
    calls = []
    provider = make(lambda request: (calls.append(request) or httpx.Response(429, headers={'Retry-After': retry_after})))
    for call in [provider.me, lambda: provider.search('other', 24, 0), lambda: provider.write(101, 'wish', exists=False)]:
        with pytest.raises(ProviderError) as caught:
            call()
        assert caught.value.code == 'RATE_LIMITED'
    assert len(calls) == 1
    provider.close()


@pytest.mark.parametrize('failure,uncertain', [(httpx.ConnectTimeout, False), (httpx.ReadTimeout, True), (httpx.WriteError, True)])
def test_write_never_retries_and_distinguishes_unsent(failure, uncertain):
    calls = []
    def handler(request):
        calls.append(request)
        raise failure('synthetic')
    provider = make(handler)
    with pytest.raises(ProviderError) as caught:
        provider.write(101, 'watching', exists=True)
    assert caught.value.uncertain == uncertain
    assert len(calls) == 1
    provider.close()


@pytest.mark.parametrize('response', [httpx.Response(200, text='<html>secret</html>'), httpx.Response(200, json={'id': True}), httpx.Response(200, content=b'x' * 2_000_001, headers={'Content-Type': 'application/json'})])
def test_invalid_or_large_dto_is_sanitized(response):
    provider = make(lambda _: response)
    with pytest.raises(ProviderError) as caught:
        provider.me()
    assert 'secret' not in caught.value.message
    provider.close()


@pytest.mark.parametrize('ua', ['python-httpx/0.28.1', 'AniTrace/1.0', 'ogas/AniTrace/0.1\r\nx-test: 1'])
def test_user_agent_requires_developer_and_app(ua):
    with pytest.raises(ValueError):
        Bangumi('synthetic', ua)


def test_search_rejects_other_subject_types_and_subject_id_mismatch():
    provider = make(lambda request: httpx.Response(200, json={'total': 1, 'limit': 24, 'offset': 0, 'data': [slim() | {'type': 1}]}))
    with pytest.raises(ProviderError):
        provider.search('fixture', 24, 0)
    provider.close()
    provider = make(lambda request: httpx.Response(200, json=slim(999)))
    with pytest.raises(ProviderError):
        provider.subject(101)
    provider.close()


@pytest.mark.parametrize('enabled,bypass,expected', [(False, False, 'direct'), (True, False, 'proxy'), (True, True, 'direct')])
def test_opt_in_environment_proxy_routes_requests_and_honors_no_proxy(monkeypatch, enabled, bypass, expected):
    import httpx._client
    for key in ('HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'NO_PROXY', 'http_proxy', 'https_proxy', 'all_proxy', 'no_proxy'):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv('HTTPS_PROXY', 'http://proxy.fixture:7890')
    if bypass:
        monkeypatch.setenv('NO_PROXY', 'api.bgm.tv')
    calls = []
    def handler(route):
        def respond(request):
            calls.append(route)
            assert request.url.host == 'api.bgm.tv'
            assert request.headers['Authorization'] == 'Bearer synthetic-secret'
            return httpx.Response(200, json={'id': 7, 'username': 'fixture'})
        return respond
    # Replace only the network transport. Real HTTPX chooses mounts from the
    # configured environment; the suite remains unable to contact real hosts.
    def transport_factory(*args, **kwargs):
        route = 'proxy' if kwargs.get('proxy') else 'direct'
        return httpx.MockTransport(handler(route))
    monkeypatch.setattr(httpx._client, 'HTTPTransport', transport_factory)
    provider = Bangumi('synthetic-secret', 'ogas/AniTrace/0.1.0', use_env_proxy=enabled)
    assert provider.me().id == 7
    assert calls == [expected]
    provider.close()


def test_search_assembles_requested_page_when_upstream_caps_at_twenty():
    offsets = []
    def handler(request):
        offset = int(request.url.params['offset'])
        offsets.append(offset)
        return httpx.Response(200, json={'total': 90, 'limit': 20, 'offset': offset,
            'data': [slim(100 + index) for index in range(offset, min(offset + 20, 90))]})
    provider = make(handler)
    result = provider.search('fixture', 50, 24)
    assert result.total == 90 and result.limit == 50 and result.offset == 24
    assert [x.id for x in result.data] == list(range(124, 174))
    assert offsets == [24, 44, 64]
    provider.close()


@pytest.mark.parametrize('failure', ['duplicate', 'total_change', 'offset_change', 'empty'])
def test_search_rejects_incomplete_or_inconsistent_assembled_page(failure):
    def handler(request):
        offset = int(request.url.params['offset'])
        data = [slim(100 + x) for x in range(offset, offset + 20)]
        if offset and failure == 'duplicate': data[0] = slim(100)
        if offset and failure == 'empty': data = []
        return httpx.Response(200, json={'total': 60 + (1 if offset and failure == 'total_change' else 0),
            'limit': 20, 'offset': offset + (1 if offset and failure == 'offset_change' else 0), 'data': data})
    provider = make(handler)
    with pytest.raises(ProviderError): provider.search('fixture', 24, 0)
    provider.close()
