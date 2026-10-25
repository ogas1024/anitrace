import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.db.models import Base
from app.db.session import Database, migration_config
from app.demo import create_demo_app
from app.main import create_app
from app.providers.demo import DEMO_WORK_ID


def test_normal_app_fails_closed_even_with_demo_header(database_path):
    with TestClient(create_app(database_path), headers={"X-AniTrace-Demo": "1"}) as client:
        assert client.get(f"/api/v1/works/{DEMO_WORK_ID}").status_code == 401
        assert client.get("/api/v1/openapi.json").status_code == 401
        assert client.get("/api/v1/health").json() == {"status": "ok"}


@pytest.mark.parametrize("base_url,remote,headers", [
    ("http://127.0.0.1:8000", "127.0.0.1", {}),
    ("http://public.example", "127.0.0.1", {"X-AniTrace-Demo": "1"}),
    ("http://127.0.0.1:8000", "192.0.2.10", {"X-AniTrace-Demo": "1"}),
    ("http://127.0.0.1:8000", "127.0.0.1", {"X-AniTrace-Demo": "1", "Origin": "https://evil.example"}),
])
def test_demo_rejects_missing_header_remote_access_and_foreign_origin(database_path, base_url, remote, headers):
    with TestClient(create_demo_app(database_path), base_url=base_url,
                    client=(remote, 50000), headers=headers) as client:
        assert client.get(f"/api/v1/works/{DEMO_WORK_ID}").status_code == 403
        assert client.get("/api/v1/openapi.json").status_code == 403


def test_demo_accepts_local_frontend_origin(client):
    assert client.get(f"/api/v1/works/{DEMO_WORK_ID}",
                      headers={"Origin": "http://127.0.0.1:5173"}).status_code == 200


def test_health_does_not_initialize_database(tmp_path):
    path = tmp_path / "missing" / "example.sqlite3"
    with TestClient(create_app(path)) as client:
        assert client.get("/api/v1/health").status_code == 503
    assert not path.exists()
    assert not path.parent.exists()


def test_database_migration_matches_models_and_enforces_foreign_keys(database_path):
    database = Database(database_path)
    try:
        assert database.is_ready()
        with database.engine.connect() as connection:
            assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
            assert connection.execute(text("PRAGMA foreign_keys")).scalar() == 1
            assert connection.execute(text("PRAGMA journal_mode")).scalar() == "wal"
            with pytest.raises(IntegrityError):
                connection.execute(text("INSERT INTO resource_notes (work_id, source_url, note, updated_at) VALUES ('missing', NULL, '', 'now')"))
            connection.rollback()
            with pytest.raises(IntegrityError):
                connection.execute(text(
                    "INSERT INTO collection_snapshots "
                    "(work_id, present, status, revision, missing_runs) VALUES (:id, 1, NULL, 0, 0)"
                ), {"id": DEMO_WORK_ID})
            connection.rollback()
        command.downgrade(migration_config(database_path), "base")
        assert set(inspect(database.engine).get_table_names()) <= {"alembic_version"}
        assert not database.is_ready()
        command.upgrade(migration_config(database_path), "head")
        assert database.is_ready()
    finally:
        database.engine.dispose()
