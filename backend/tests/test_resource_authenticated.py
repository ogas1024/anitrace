"""P2 resource flows against the formal app, never the demo boundary."""
from dataclasses import replace

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.errors import ApiError
from app.db.models import Work
from app.db.session import Database
from app.main import create_app
from app.resources.tags import ResourceTags
from test_auth import ORIGIN, WORK_ID, login, password_hash, production, settings
from test_collections import app, put, sync, work

TITLE = "[LoliHouse] Example [1080p HEVC][简繁内封字幕]"
URL = "https://dmhy.org/topics/view/123_Example.html"
PATH = f"/api/v1/works/{WORK_ID}"


@pytest.fixture
def formal(production):
    database = Database(production.database_path)
    with database.sessions() as session:
        session.add(Work(id=WORK_ID, bangumi_subject_id=101, name="Synthetic", name_cn="合成作品",
                         summary="", metadata_checked_at="2026-10-26T00:00:00Z", created_at="2026-10-26T00:00:00Z"))
        session.commit()
    database.engine.dispose()
    with TestClient(create_app(settings=production), base_url=ORIGIN) as client:
        yield client


def test_inspect_and_replace_reject_unauthenticated_and_cross_site_before_read(formal, monkeypatch):
    calls = []
    async def fetch(url, *, proxy_url):
        calls.append(url)
        return TITLE
    monkeypatch.setattr("app.api.routes.fetch_title", fetch)
    for headers in ({}, {"X-AniTrace-Demo": "1"}):
        assert formal.post("/api/v1/resources/inspect", json={"source_url": URL}, headers=headers).status_code == 401
        assert formal.put(PATH + "/resource", json={"source_url": URL, "note": ""}, headers=headers).status_code == 401
    csrf = login(formal).json()["csrf_token"]
    for headers in ({"Origin": ORIGIN}, {"Origin": "https://other.example", "X-CSRF-Token": csrf}):
        assert formal.post("/api/v1/resources/inspect", json={"source_url": URL}, headers=headers).status_code == 403
        assert formal.put(PATH + "/resource", json={"source_url": URL, "note": ""}, headers=headers).status_code == 403
    assert calls == []
    assert formal.get(PATH).json()["resource"]["updated_at"] is None


@pytest.mark.parametrize("auth", ["session", "bearer"])
def test_formal_inspect_correct_save_restart_and_replace(formal, production, monkeypatch, auth):
    calls = []
    async def fetch(url, *, proxy_url):
        calls.append(url)
        return TITLE
    monkeypatch.setattr("app.api.routes.fetch_title", fetch)
    if auth == "session":
        csrf = login(formal).json()["csrf_token"]
        headers = {"Origin": ORIGIN, "X-CSRF-Token": csrf}
    else:
        headers = {"Authorization": f"Bearer {production.agent_token}"}
    before = formal.get(PATH, headers=headers).json()
    parsed = formal.post("/api/v1/resources/inspect", json={"source_url": URL}, headers=headers)
    assert parsed.status_code == 200
    assert parsed.json() == formal.post("/api/v1/resources/inspect", json={"title": TITLE}, headers=headers).json()
    assert formal.get(PATH, headers=headers).json() == before
    payload = {"source_url": URL, "note": "手工确认", "source_title": TITLE,
               "tags": parsed.json()["tags"] | {"resolution": "720p"}}
    def no_reparse(_title):
        raise AssertionError("Saving and reading confirmed fields must never reparse")
    monkeypatch.setattr("app.api.routes.parse_title", no_reparse)
    monkeypatch.setattr("app.resources.parser.parse_title", no_reparse)
    saved = formal.put(PATH + "/resource", json=payload, headers=headers)
    assert saved.status_code == 200 and saved.json()["tags"]["resolution"] == "720p"
    assert calls == [URL]  # Neither save nor GET may fetch or reparse.
    with TestClient(create_app(settings=production), base_url=ORIGIN,
                    headers={"Authorization": f"Bearer {production.agent_token}"}) as restarted:
        detail = restarted.get(PATH).json()
        assert detail["resource"] == saved.json()
        assert detail["collection"] == before["collection"] and detail["media"] == before["media"]
        newer = restarted.put(PATH + "/resource", json={"source_url": "https://future.example/new", "note": "new"})
        assert newer.status_code == 200
        assert newer.json()["source_title"] is None and newer.json()["tags"] == ResourceTags().model_dump()
        assert restarted.put(PATH + "/resource", json={"source_url": None, "note": ""}).json()["source_url"] is None
    assert calls == [URL]


def test_failure_then_paste_preserves_resource_without_provider_baseline(formal, monkeypatch):
    csrf = login(formal).json()["csrf_token"]
    headers = {"Origin": ORIGIN, "X-CSRF-Token": csrf}
    saved = formal.put(PATH + "/resource", json={"source_url": URL, "note": "keep"}, headers=headers).json()
    async def unavailable(url, *, proxy_url):
        raise ApiError(502, "SOURCE_UNAVAILABLE", "请粘贴标题。")
    monkeypatch.setattr("app.api.routes.fetch_title", unavailable)
    assert formal.post("/api/v1/resources/inspect", json={"source_url": URL}, headers=headers).status_code == 502
    assert formal.get(PATH).json()["resource"] == saved
    parsed = formal.post("/api/v1/resources/inspect", json={"title": TITLE}, headers=headers).json()
    assert formal.put(PATH + "/resource", json={"source_url": URL, "note": "keep", "source_title": TITLE,
                                                "tags": parsed["tags"]}, headers=headers).status_code == 200
    assert formal.get(PATH).json()["collection"] == {"present": False, "status": None, "revision": 0}


def test_status_writes_and_sync_never_overwrite_corrected_resource(app):
    assert sync(app)["state"] == "succeeded"
    _, client, _ = app
    detail = work(client)
    path = f"/api/v1/works/{detail['id']}"
    payload = {"source_url": "https://nyaa.si/view/123", "note": "keep", "source_title": TITLE,
               "tags": {"resolution": "720p"}}
    saved = client.put(path + "/resource", json=payload).json()
    assert client.get(path).json()["collection"] == detail["collection"]
    assert put(client, detail).status_code == 200
    assert sync(app)["state"] == "succeeded"
    assert client.get(path).json()["resource"] == saved
    assert client.get(path).json()["collection"]["status"] == "watching"


@pytest.mark.parametrize(("source_url", "target", "html"), [
    (URL, URL, f'<div class="topic-title"><h3>{TITLE}</h3></div>'),
    ("https://mikanime.tv/Home/Episode/" + "a" * 40,
     "https://mikanani.me/Home/Episode/" + "a" * 40,
     f'<title>{TITLE} - Mikan Project</title><p class="episode-title">{TITLE} [10MB]</p>'),
])
def test_public_readers_use_only_the_configured_resource_proxy(production, monkeypatch, source_url, target, html):
    proxy = "http://resource-proxy.example:8888"
    calls = []
    original_client = httpx.AsyncClient

    def reader_client(**kwargs):
        assert kwargs["proxy"] == proxy
        assert kwargs["trust_env"] is False
        assert kwargs["follow_redirects"] is False

        def upstream(request):
            assert str(request.url) == target
            assert "authorization" not in request.headers and "cookie" not in request.headers
            calls.append(target)
            return httpx.Response(200, text=html, headers={"content-type": "text/html"})

        return original_client(transport=httpx.MockTransport(upstream), trust_env=False)

    monkeypatch.setattr("app.providers.resource_http.httpx.AsyncClient", reader_client)
    settings = replace(production, resource_proxy_url=proxy, bangumi_proxy_url="http://bangumi-proxy.example:8888")
    with TestClient(create_app(settings=settings), base_url=ORIGIN,
                    headers={"Authorization": f"Bearer {production.agent_token}"}) as client:
        response = client.post("/api/v1/resources/inspect", json={"source_url": source_url})
        assert response.status_code == 200
        assert response.json()["source_title"] == TITLE
        assert response.json()["tags"]["resolution"] == "1080p"
    assert calls == [target]
