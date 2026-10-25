from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.cli import initialize_demo
from app.db.models import CollectionSnapshot, ResourceNote
from app.demo import create_demo_app
from app.providers.demo import DEMO_WORK_ID
from app.services.resources import utc_now
from app.resources.tags import ResourceTags

WORK = f"/api/v1/works/{DEMO_WORK_ID}"
RESOURCE = f"{WORK}/resource"


def test_replace_clear_and_restart_preserve_other_data(client, database_path):
    with client.app.state.database.sessions() as session:
        session.add(CollectionSnapshot(
            work_id=DEMO_WORK_ID, present=True, status="watching", revision=7,
            missing_runs=0, confirmed_at=utc_now(), first_collected_locally_at=utc_now(),
        ))
        session.commit()
    before = client.get(WORK).json()
    assert before["resource"] == {"source_url": None, "note": "", "source_title": None,
                                  "tags": ResourceTags().model_dump(), "updated_at": None}
    original_url = "https://example.org/releases/1?version=1080p#details"
    saved = client.put(RESOURCE, json={"source_url": original_url, "note": "当前版本\n中文字幕"})
    assert saved.status_code == 200
    assert saved.json()["source_url"] == original_url
    assert saved.json()["updated_at"].endswith("Z")
    assert client.get(WORK).json()["collection"] == before["collection"]

    changed = {"source_url": "https://example.org/releases/2", "note": "换成新版本"}
    assert client.put(RESOURCE, json=changed).status_code == 200
    with client.app.state.database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(ResourceNote)) == 1

    # A new application/engine reads the same disk database. Seeding is non-destructive.
    initialize_demo(database_path)
    with TestClient(create_demo_app(database_path), base_url="http://127.0.0.1:8000",
                    client=("127.0.0.1", 50001), headers={"X-AniTrace-Demo": "1"}) as restarted:
        work = restarted.get(WORK).json()
        assert work["resource"]["note"] == changed["note"]
        assert work["collection"] == before["collection"]
        cleared = restarted.put(RESOURCE, json={"source_url": None, "note": ""})
        assert cleared.status_code == 200
        assert restarted.get(WORK).json()["resource"]["source_url"] is None
        assert restarted.get(WORK).json()["resource"]["note"] == ""
        assert restarted.get(WORK).json()["collection"] == before["collection"]


@pytest.mark.parametrize("invalid", [
    {}, {"source_url": None}, {"note": "missing URL"},
    {"source_url": None, "note": "", "history": True},
    {"source_url": None, "note": 12},
    {"source_url": None, "note": "字" * 2001},
    *[{"source_url": url, "note": ""} for url in [
        "", "javascript:alert(1)", "file:///tmp/example", "ftp://example.org/file",
        "https:example.org/path", "https:///example.org/path",
        "https://user:do-not-echo@example.org/item", "https://@example.org/item",
        "https://example.org:bad/item", "https://example.org/with space",
        "https://example.org/line\nbreak", "https://example.org/\\path",
        "https://example.org/" + "x" * 4096,
    ]],
])
def test_invalid_input_does_not_destroy_existing_resource(client, invalid):
    valid = {"source_url": "https://example.org/current", "note": "保留这条"}
    saved = client.put(RESOURCE, json=valid).json()
    response = client.put(RESOURCE, json=invalid)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert response.json()["error"]["request_id"] == response.headers["X-Request-ID"]
    assert "do-not-echo" not in response.text
    assert client.get(WORK).json()["resource"] == saved


def test_exact_length_limits_and_url_text_are_preserved(client):
    prefix = "https://example.org/"
    url = prefix + "a" * (4096 - len(prefix))
    response = client.put(RESOURCE, json={"source_url": url, "note": "字" * 2000})
    assert response.status_code == 200
    assert response.json()["source_url"] == url
    assert len(response.json()["note"]) == 2000
    normalized = client.put(RESOURCE, json={"source_url": "HTTPS://example.org/Case?x=1", "note": ""})
    assert normalized.json()["source_url"] == "https://example.org/Case?x=1"


def test_unknown_and_malformed_ids_do_not_create_notes(client):
    unknown = f"/api/v1/works/{uuid4()}"
    assert client.get(unknown).status_code == 404
    assert client.put(unknown + "/resource", json={"source_url": None, "note": ""}).status_code == 404
    assert client.get("/api/v1/works/not-a-uuid").status_code == 422
    with client.app.state.database.sessions() as session:
        assert session.scalar(select(func.count()).select_from(ResourceNote)) == 0


def test_openapi_matches_routes_and_required_replace_fields(client):
    response = client.get("/api/v1/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    operation = schema["paths"]["/api/v1/works/{work_id}/resource"]["put"]
    assert operation["operationId"] == "replaceWorkResource"
    assert operation["responses"]["422"]["content"]["application/json"]["schema"]["$ref"].endswith("/ErrorResponse")
    model = schema["components"]["schemas"]["ResourceInput"]
    assert set(model["required"]) == {"source_url", "note"}
    assert model["additionalProperties"] is False
    assert client.get("/openapi.json").status_code == 404
    assert client.get("/docs").status_code == 404
