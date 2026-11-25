import httpx
import pytest
from fastapi.testclient import TestClient

from app.api import connection_settings as routes
from app.db.models import ProviderState
from app.main import create_app
from app.providers.bangumi import Bangumi
from app.providers.emby import Emby
from test_auth import ORIGIN, login, password_hash, production, production_client, settings


@pytest.mark.parametrize("provider", ["bangumi", "emby"])
def test_verify_before_save_and_rotate(production, production_client, monkeypatch, provider):
    client = production_client
    token = "synthetic-new-service-key"
    path = f"/api/v1/integrations/{provider}/credentials"
    payload = {"token": token}
    identity = ["42"]
    reject = [False]
    calls = []

    def upstream(request):
        assert request.method == "GET"
        calls.append(request.url.path)
        if reject[0]:
            return httpx.Response(403)
        if request.url.path == "/v0/me":
            assert request.headers["authorization"] == "Bearer " + token
            return httpx.Response(200, json={"id": int(identity[0]), "username": "合成账号"})
        assert request.headers["x-emby-token"] == token
        if request.url.path.endswith("/System/Info"):
            return httpx.Response(200, json={"Id": identity[0], "ServerName": "合成服务器"})
        assert request.url.path.endswith("/Library/MediaFolders")
        return httpx.Response(200, json={"Items": [], "TotalRecordCount": 0})

    mock = httpx.MockTransport(upstream)
    monkeypatch.setattr(routes, "Bangumi", lambda *args, **kw: Bangumi(*args, **kw, transport=mock))
    monkeypatch.setattr(routes, "Emby", lambda *args, **kw: Emby(*args, **kw, transport=mock))
    if provider == "emby":
        payload["base_url"] = "https://emby.example"
    override = production.data_dir / f"{provider}.json"
    assert client.put(path, json=payload, headers={"Authorization": f"Bearer {production.agent_token}"}).status_code == 401
    csrf = login(client).json()["csrf_token"]
    headers = {"Origin": ORIGIN, "X-CSRF-Token": csrf}
    assert client.put(path, json=payload).status_code == 403
    assert not calls
    with client.app.state.database.sessions.begin() as db:
        db.get(ProviderState, provider).identity = "42"
    identity[0] = "43"
    assert client.put(path, json=payload, headers=headers).status_code == 409
    assert not override.exists()
    identity[0] = "42"
    saved = client.put(path, json=payload, headers=headers)
    assert saved.status_code == 200 and saved.json()["identity"] == "42"
    assert token not in saved.text
    assert override.stat().st_mode & 0o777 == 0o600
    status = next(row for row in client.get("/api/v1/integrations").json() if row["provider"] == provider)
    assert status["error_code"] == "SYNC_REQUIRED" and status["last_success_at"] is None
    original = override.read_bytes()
    reject[0] = True
    failed = client.put(path, json=payload, headers=headers)
    assert failed.status_code == 503 and token not in failed.text
    assert override.read_bytes() == original
    assert token not in client.get("/api/v1/export").text
    with TestClient(create_app(settings=production), base_url=ORIGIN) as restarted:
        assert login(restarted).status_code == 200
        config = restarted.get("/api/v1/integrations/configuration")
        assert config.json()[provider + "_in_settings"] and token not in config.text
        assert getattr(restarted.app.state.settings, provider + "_token") == token


def test_bangumi_proxy_first_setup_rotation_failure_and_restart(production, production_client, monkeypatch):
    from app.private_settings import connection_settings
    client = production_client
    headers = {"Origin": ORIGIN, "X-CSRF-Token": login(client).json()["csrf_token"]}
    endpoint = "/api/v1/integrations/bangumi/credentials"
    token = "synthetic-key"
    proxy = "http://fixture:private-pass@proxy.invalid:8080"
    calls = []

    def transport_factory(*args, proxy=None, **kwargs):
        def respond(request):
            assert request.method == "GET" and request.url.path == "/v0/me"
            assert request.headers["authorization"] == f"Bearer {token}"
            host = proxy.url.host if proxy else None
            calls.append(host)
            if host == "unavailable.invalid":
                return httpx.Response(503)
            return httpx.Response(200, json={"id": 42, "username": "fixture"})
        return httpx.MockTransport(respond)

    monkeypatch.setattr(httpx._client, "HTTPTransport", transport_factory)
    assert client.put(endpoint, headers=headers, json={"proxy_url": proxy}).status_code == 422
    assert not calls
    assert client.put(endpoint, headers=headers, json={"token": token, "proxy_url": proxy}).status_code == 200
    assert calls == ["proxy.invalid"]
    path = production.data_dir / "bangumi.json"
    original = path.read_bytes()
    with TestClient(create_app(settings=production), base_url=ORIGIN) as restarted:
        login(restarted)
        configuration = restarted.get("/api/v1/integrations/configuration")
        assert configuration.json()["bangumi_proxy_mode"] == "custom"
        assert configuration.json()["bangumi_has_token"]
        assert "private-pass" not in configuration.text and token not in configuration.text
        assert restarted.app.state.collections.require_provider().me().id == 42 and calls[-1] == "proxy.invalid"
    previous = client.app.state.collections.provider
    for url, status in [("file:///private-pass", 422), ("http://unavailable.invalid", 502)]:
        failed = client.put(endpoint, headers=headers, json={"proxy_url": url})
        assert failed.status_code == status
        assert path.read_bytes() == original and "private-pass" not in failed.text
        assert client.app.state.collections.provider is previous
    assert client.put(endpoint, headers=headers, json={"proxy_url": "https://new.invalid"}).status_code == 200
    assert calls[-1] == "new.invalid"
    assert client.put(endpoint, headers=headers, json={"token": token}).status_code == 200
    assert calls[-1] == "new.invalid"
    assert client.put(endpoint, headers=headers, json={"proxy_url": ""}).status_code == 200
    assert calls[-1] is None and connection_settings(production).bangumi_proxy_url == ""
    assert client.put(endpoint, headers=headers, json={"proxy_url": None}).status_code == 200
    assert connection_settings(production).bangumi_proxy_url is None
    assert client.app.state.settings.bangumi_proxy_url is None


def test_proxy_only_keeps_using_deployed_token_after_restart(production, monkeypatch):
    from dataclasses import replace
    from app.private_settings import connection_settings
    deployed = replace(production, bangumi_token="deployed-token", bangumi_user_agent="fixture/AniTrace")
    def respond(request):
        assert request.headers["authorization"] == "Bearer deployed-token"
        return httpx.Response(200, json={"id": 42, "username": "fixture"})
    monkeypatch.setattr(httpx._client, "HTTPTransport", lambda **kw: httpx.MockTransport(respond))
    with TestClient(create_app(settings=deployed), base_url=ORIGIN) as client:
        headers = {"Origin": ORIGIN, "X-CSRF-Token": login(client).json()["csrf_token"]}
        response = client.put("/api/v1/integrations/bangumi/credentials", headers=headers, json={"proxy_url": "http://proxy.invalid"})
        assert response.status_code == 200
    restored = connection_settings(replace(deployed, bangumi_token="rotated-deployed-token"))
    assert restored.bangumi_token == "rotated-deployed-token" and not restored.bangumi_token_in_settings
    assert restored.bangumi_proxy_url == "http://proxy.invalid"
    assert "deployed-token" not in (deployed.data_dir / "bangumi.json").read_text()
