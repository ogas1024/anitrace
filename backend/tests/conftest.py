import httpx
import pytest
from fastapi.testclient import TestClient

from app.cli import initialize_demo
from app.demo import create_demo_app


@pytest.fixture(autouse=True)
def no_real_http(monkeypatch):
    def reject(*_args, **_kwargs):
        raise AssertionError("Tests must not call a real HTTP provider")

    async def reject_async(*_args, **_kwargs):
        raise AssertionError("Tests must not call a real HTTP provider")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", reject)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", reject_async)


@pytest.fixture
def database_path(tmp_path):
    path = tmp_path / "example.sqlite3"
    initialize_demo(path)
    return path


@pytest.fixture
def client(database_path):
    with TestClient(create_demo_app(database_path), base_url="http://127.0.0.1:8000",
                    client=("127.0.0.1", 50000),
                    headers={"X-AniTrace-Demo": "1"}) as client:
        yield client
