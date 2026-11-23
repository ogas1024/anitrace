from dataclasses import replace
from datetime import timedelta
import json
import secrets

from argon2 import PasswordHasher
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.auth.service import COOKIE_NAME, now_utc, timestamp, token_hash
from app.cli import initialize_production
from app.config import Settings
from app.db.models import LoginSession, Work
from app.db.session import Database
from app.main import create_app

ORIGIN = "https://anitrace.example"
PASSWORD = "test-only password 2026"
USERNAME = "local-admin"
WORK_ID = "99e31ff1-ebec-4098-8366-456866b73970"


@pytest.fixture(scope="session")
def password_hash():
    return PasswordHasher().hash(PASSWORD)


@pytest.fixture
def settings(tmp_path, password_hash):
    return Settings(data_dir=tmp_path / "production", public_origin=ORIGIN,
                    admin_username=USERNAME, password_hash=password_hash,
                    agent_token=secrets.token_urlsafe(32), auto_sync=False)


@pytest.fixture
def production(settings):
    initialize_production(settings)
    return settings


@pytest.fixture
def production_client(production):
    with TestClient(create_app(settings=production), base_url=ORIGIN) as client:
        yield client


def login(client, **overrides):
    return client.post("/api/v1/auth/login", json={"username": USERNAME, "password": PASSWORD, **overrides}, headers={"Origin": ORIGIN})


def test_login_session_csrf_logout_and_restart(production, production_client):
    client = production_client
    assert client.get("/api/v1/preferences").status_code == 401
    result = login(client)
    assert result.status_code == 200 and result.json()["authenticated"] is True
    csrf = result.json()["csrf_token"]
    raw = client.cookies.get(COOKIE_NAME)
    cookie = result.headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=lax" in cookie and "path=/" in cookie
    assert "domain=" not in cookie and "max-age=604800" in cookie
    assert client.get("/api/v1/auth/session").json()["csrf_token"] == csrf
    database = Database(production.database_path)
    with database.sessions() as session:
        record = session.scalar(select(LoginSession))
        assert record.token_hash == token_hash(raw) and record.token_hash != raw
        assert csrf not in json.dumps(record.__dict__, default=str)
    database.engine.dispose()
    assert client.get("/api/v1/preferences").headers["cache-control"] == "no-store"
    with TestClient(create_app(settings=production), base_url=ORIGIN, cookies={COOKIE_NAME: raw}) as restarted:
        assert restarted.get("/api/v1/auth/session").json()["csrf_token"] == csrf
        saved = restarted.patch("/api/v1/preferences", json={"show_ratings": True}, headers={"Origin": ORIGIN, "X-CSRF-Token": csrf})
        assert saved.json() == {"show_ratings": True}
        response = restarted.post("/api/v1/auth/logout", headers={"Origin": ORIGIN, "X-CSRF-Token": csrf})
        assert response.status_code == 204 and response.content == b""
        assert restarted.get("/api/v1/auth/session").status_code == 401
    assert client.get("/api/v1/preferences").status_code == 401


@pytest.mark.parametrize("origin", [None, "https://evil.example", "null", ORIGIN + ".evil"])
def test_login_rejects_missing_and_foreign_origin(production_client, origin):
    result = production_client.post("/api/v1/auth/login", json={"username": USERNAME, "password": PASSWORD}, headers={"Origin": origin} if origin else {})
    assert result.status_code == 403 and COOKIE_NAME not in result.cookies


@pytest.mark.parametrize("headers", [
    {}, {"Origin": ORIGIN}, {"X-CSRF-Token": "valid"},
    {"Origin": "https://evil.example", "X-CSRF-Token": "valid"},
    {"Origin": ORIGIN, "X-CSRF-Token": "wrong"},
])
def test_cookie_writes_require_both_origin_and_csrf(production_client, headers):
    client = production_client
    csrf = login(client).json()["csrf_token"]
    headers = {key: csrf if value == "valid" else value for key, value in headers.items()}
    assert client.patch("/api/v1/preferences", json={"show_ratings": True}, headers=headers).status_code == 403
    assert client.get("/api/v1/preferences").json() == {"show_ratings": False}
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 403
    assert client.get("/api/v1/auth/session").status_code == 200


def test_wrong_login_uniform_errors_and_source_limit_ignores_untrusted_xff(production_client, caplog):
    client = production_client
    for i in range(5):
        result = client.post("/api/v1/auth/login", json={"username": USERNAME if i % 2 else "unknown", "password": "wrong-password"},
                             headers={"Origin": ORIGIN, "X-Forwarded-For": f"192.0.2.{i}"})
        assert result.status_code == 401 and result.json()["error"]["code"] == "INVALID_CREDENTIALS"
        assert "wrong-password" not in result.text
    result = login(client)
    assert result.status_code == 429 and result.headers["Retry-After"] == "60"
    assert PASSWORD not in caplog.text and "wrong-password" not in caplog.text


def test_limit_also_applies_across_ips_and_expires(production, monkeypatch):
    from app.auth import service
    now = [10.0]
    monkeypatch.setattr(service.time, "monotonic", lambda: now[0])
    app = create_app(settings=production)
    with TestClient(app, base_url=ORIGIN):
        for i in range(5):
            with TestClient(app, base_url=ORIGIN, client=(f"192.0.2.{i}", 50000)) as client:
                assert login(client, password="wrong").status_code == 401
        with TestClient(app, base_url=ORIGIN, client=("192.0.2.99", 50000)) as client:
            assert login(client).status_code == 429
            now[0] = 70.1
            assert login(client).status_code == 200


def test_session_expiry_and_unknown_cookie(production, production_client):
    client = production_client
    assert login(client).status_code == 200
    database = Database(production.database_path)
    with database.sessions() as session:
        session.get(LoginSession, token_hash(client.cookies.get(COOKIE_NAME))).expires_at = timestamp(now_utc() - timedelta(seconds=1))
        session.commit()
    database.engine.dispose()
    assert client.get("/api/v1/auth/session").status_code == 401
    client.cookies.clear()
    client.cookies.set(COOKIE_NAME, "unknown")
    assert client.get("/api/v1/preferences").status_code == 401


def test_password_rotation_revokes_all_sessions_permanently(production):
    old = []
    for _ in range(2):
        with TestClient(create_app(settings=production), base_url=ORIGIN) as client:
            old.append(login(client).cookies.get(COOKIE_NAME))
    changed = replace(production, password_hash=PasswordHasher().hash("replacement password"))
    with TestClient(create_app(settings=changed), base_url=ORIGIN) as client:
        for raw in old:
            client.cookies.clear()
            client.cookies.set(COOKIE_NAME, raw)
            assert client.get("/api/v1/auth/session").status_code == 401
    with TestClient(create_app(settings=production), base_url=ORIGIN, cookies={COOKIE_NAME: old[-1]}) as client:
        assert client.get("/api/v1/auth/session").status_code == 401


def test_login_rotates_current_browser_session(production_client):
    client = production_client
    first = login(client)
    second = login(client)
    assert first.cookies[COOKIE_NAME] != second.cookies[COOKIE_NAME]
    client.cookies.clear()
    client.cookies.set(COOKIE_NAME, first.cookies[COOKIE_NAME])
    assert client.get("/api/v1/preferences").status_code == 401


def test_development_cookie_http_exception(production):
    settings = replace(production, environment="development", public_origin="http://127.0.0.1:5173")
    with TestClient(create_app(settings=settings), base_url=settings.public_origin) as client:
        response = client.post("/api/v1/auth/login", json={"username": USERNAME, "password": PASSWORD}, headers={"Origin": settings.public_origin})
        assert response.status_code == 200 and "secure" not in response.headers["set-cookie"].lower()
        assert client.get("/api/v1/auth/session").status_code == 200


def test_agent_bearer_business_reads_writes_openapi_and_unrelated_cookie(production, production_client):
    client = production_client
    client.cookies.set("unrelated", "fine")
    headers = {"Authorization": f"Bearer {production.agent_token}"}
    assert client.get("/api/v1/preferences", headers=headers).status_code == 200
    assert client.patch("/api/v1/preferences", headers=headers, json={"show_ratings": True}).json() == {"show_ratings": True}
    schema = client.get("/api/v1/openapi.json", headers=headers).json()
    assert schema["components"]["securitySchemes"]["SessionCookie"]["in"] == "cookie"
    assert schema["components"]["securitySchemes"]["AgentBearer"]["scheme"] == "bearer"
    assert schema["paths"]["/api/v1/preferences"]["get"]["security"] == [{"SessionCookie": []}, {"AgentBearer": []}]
    assert schema["paths"]["/api/v1/auth/session"]["get"]["security"] == [{"SessionCookie": []}]
    assert client.get("/api/v1/auth/session", headers=headers).status_code == 401
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 401
    assert production.agent_token not in json.dumps(schema)


@pytest.mark.parametrize("authorization", ["Bearer invalid", "bearer", "Basic invalid"])
def test_invalid_auth_never_falls_back_to_cookie(production_client, authorization):
    client = production_client
    assert login(client).status_code == 200
    result = client.get("/api/v1/preferences", headers={"Authorization": authorization})
    expected = 400 if authorization.lower().startswith("bearer") else 401
    assert result.status_code == expected


def test_mixed_cookie_bearer_rejected_even_if_cookie_invalid(production, production_client):
    client = production_client
    client.cookies.set(COOKIE_NAME, "invalid")
    headers = {"Authorization": f"Bearer {production.agent_token}", "Origin": ORIGIN}
    for method, path in (("get", "/preferences"), ("get", "/auth/session"), ("post", "/auth/logout"), ("get", "/openapi.json")):
        result = getattr(client, method)("/api/v1" + path, headers=headers)
        assert result.status_code == 400 and result.json()["error"]["code"] == "AUTH_METHOD_CONFLICT"
    assert client.post("/api/v1/auth/login", headers=headers, json={"username": USERNAME, "password": PASSWORD}).status_code == 400


def test_bearer_disabled_and_rotated_on_restart(production):
    for token in (None, secrets.token_urlsafe(32)):
        with TestClient(create_app(settings=replace(production, agent_token=token)), base_url=ORIGIN) as client:
            assert client.get("/api/v1/preferences", headers={"Authorization": f"Bearer {production.agent_token}"}).status_code == 401
            if token:
                assert client.get("/api/v1/preferences", headers={"Authorization": f"Bearer {token}"}).status_code == 200


def test_formal_routes_never_accept_demo_or_expose_demo_data(production_client, production):
    client = production_client
    for path in ("/preferences", "/integrations", "/openapi.json", f"/works/{WORK_ID}", "/operations/00000000-0000-0000-0000-000000000001"):
        assert client.get("/api/v1" + path, headers={"X-AniTrace-Demo": "1"}).status_code == 401
    assert client.get("/api/v1/demo/catalog", headers={"Authorization": f"Bearer {production.agent_token}"}).status_code == 404
    assert all("/demo/" not in route.path for route in client.app.routes if hasattr(route, "path"))
    assert login(client).status_code == 200
    result = client.get("/api/v1/integrations")
    assert all(item["configured"] is False and item["state"] == "not_configured" for item in result.json())
    assert all(item["last_success_at"] is None for item in result.json())
    assert client.get("/api/v1/health").json() == {"status": "ok"}


def test_local_resource_under_real_auth_persists_without_provider(production, production_client):
    database = Database(production.database_path)
    with database.sessions() as session:
        session.add(Work(id=WORK_ID, bangumi_subject_id=99999999, name="Test", name_cn="合成测试", summary="", image_url=None,
                         air_date=None, score=None, rank=None, metadata_checked_at=timestamp(now_utc()), created_at=timestamp(now_utc())))
        session.commit()
    database.engine.dispose()
    client = production_client
    csrf = login(client).json()["csrf_token"]
    resource = {"source_url": "https://example.org/resource", "note": "保留备注", "source_title": "[Group] 1080p", "tags": {"resolution": "720p"}}
    assert client.put(f"/api/v1/works/{WORK_ID}/resource", json=resource, headers={"Origin": ORIGIN, "X-CSRF-Token": csrf}).status_code == 200
    raw = client.cookies[COOKIE_NAME]
    with TestClient(create_app(settings=production), base_url=ORIGIN, cookies={COOKIE_NAME: raw}) as restarted:
        work = restarted.get(f"/api/v1/works/{WORK_ID}").json()
        assert work["resource"]["tags"]["resolution"] == "720p"
        assert work["resource"]["source_title"] == "[Group] 1080p"
        assert work["collection"] == {"present": False, "status": None, "revision": 0}
        assert work["media"]["state"] == "unlinked"


def test_input_errors_dont_echo_password_or_extra_fields(production_client):
    client = production_client
    result = client.post("/api/v1/auth/login", json={"username": USERNAME, "password": PASSWORD, "token": "synthetic-secret"}, headers={"Origin": ORIGIN})
    assert result.status_code == 422 and PASSWORD not in result.text and "synthetic-secret" not in result.text
    csrf = login(client).json()["csrf_token"]
    result = client.patch("/api/v1/preferences", json={"show_ratings": "false", "extra": True}, headers={"Origin": ORIGIN, "X-CSRF-Token": csrf})
    assert result.status_code == 422


@pytest.mark.parametrize("rename,rotate", [(True, False), (False, True), (True, True)])
def test_account_changes_persist_revoke_and_recover(production, production_client, rename, rotate):
    client = production_client
    csrf = login(client).json()["csrf_token"]
    session_cookie = client.cookies[COOKIE_NAME]
    headers = {"Origin": ORIGIN, "X-CSRF-Token": csrf}
    name = "新账号" if rename else USERNAME
    password = "new synthetic password" if rotate else PASSWORD
    changes = dict(current_password=PASSWORD, new_username=name if rename else None,
                   new_password=password if rotate else None)
    path = "/api/v1/auth/account"
    assert client.put(path, json=changes).status_code == 403
    assert client.put(path, json=changes | {"current_password": "incorrect"}, headers=headers).status_code == 403
    assert client.get("/api/v1/auth/session").status_code == 200
    assert client.patch("/api/v1/preferences", json={"show_ratings": True}, headers=headers).status_code == 200
    assert client.put(path, json=changes, headers=headers).status_code == 204
    override = production.data_dir / "account.json"
    assert override.stat().st_mode & 0o777 == 0o600
    assert password not in override.read_text()
    with TestClient(create_app(settings=production), base_url=ORIGIN, cookies={COOKIE_NAME: session_cookie}) as restarted:
        assert restarted.get("/api/v1/auth/session").status_code == 401
        assert login(restarted).status_code == 401
        assert login(restarted, username=name, password=password).status_code == 200
        assert restarted.get("/api/v1/preferences").json()["show_ratings"] is True
    override.rename(override.with_suffix(".saved"))
    with TestClient(create_app(settings=production), base_url=ORIGIN) as recovered:
        assert login(recovered).status_code == 200
        assert recovered.get("/api/v1/preferences").json()["show_ratings"] is True
