from dataclasses import replace
import json
from pathlib import Path
import secrets
import sqlite3
from types import SimpleNamespace
from uuid import uuid4

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError
from starlette.requests import Request

from app.auth.service import LoginLimiter, source_ip
from app.cli import initialize_demo, initialize_production, migrate_production, write_password_hash
from app.config import ConfigurationError, Settings
from app.db.models import Base, CollectionSnapshot, Instance, Operation, Preference, ProviderState, ResourceNote, Work
from app.db.session import Database, migration_config
from app.main import create_app


@pytest.fixture
def settings(tmp_path):
    return Settings(data_dir=tmp_path / "formal", environment="development", public_origin="http://127.0.0.1:5173",
                    admin_username="admin", password_hash=PasswordHasher().hash("synthetic password"), auto_sync=False,
                    agent_token=secrets.token_urlsafe(32))


def add_work(session):
    work_id = str(uuid4())
    session.add(Work(id=work_id, bangumi_subject_id=123456, name="Fixture", name_cn="临时作品", summary="keep", image_url=None,
                     air_date=None, score=None, rank=None, metadata_checked_at="2026-10-26T00:00:00Z", created_at="2026-10-26T00:00:00Z"))
    session.flush()
    session.add(CollectionSnapshot(work_id=work_id, present=True, status="watching", revision=3, missing_runs=0,
                                   confirmed_at="2026-10-26T00:00:00Z", first_collected_locally_at="2026-10-26T00:00:00Z"))
    return work_id


def operation(**overrides):
    value = dict(id=str(uuid4()), kind="bangumi_sync", state="running", request_key=None, work_id=None,
                 target_status=None, expected_revision=None, payload_hash=None, created_at="2026-10-26T00:00:00Z",
                 finished_at=None, error_code=None, error_message=None, result_http_status=None, result_body=None)
    return Operation(**(value | overrides))


def test_new_init_idempotency_no_fixtures_and_no_implicit_health_init(settings):
    with TestClient(create_app(settings=settings)) as client:
        assert client.get("/api/v1/health").status_code == 503
    assert not settings.data_dir.exists()
    initialize_production(settings)
    database = Database(settings.database_path)
    with database.sessions() as session:
        assert session.get(Instance, 1).mode == "production"
        assert list(session.scalars(select(Work))) == []
        assert session.get(Preference, 1).show_ratings is False
        assert {x.provider for x in session.scalars(select(ProviderState))} == {"bangumi", "emby"}
        session.get(Preference, 1).show_ratings = True
        session.commit()
    initialize_production(settings)
    with database.sessions() as session:
        assert session.get(Preference, 1).show_ratings is True
    with database.engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
        assert connection.execute(text("PRAGMA integrity_check")).scalar() == "ok"
    database.engine.dispose()


def test_init_refuses_existing_arbitrary_database_and_demo(settings):
    settings.data_dir.mkdir()
    settings.database_path.write_bytes(b"existing user file")
    with pytest.raises(ValueError, match="拒绝覆盖"):
        initialize_production(settings)
    assert settings.database_path.read_bytes() == b"existing user file"


def test_production_and_demo_cannot_relabel_each_other(settings, tmp_path):
    initialize_production(settings)
    with pytest.raises(ValueError, match="生产"):
        initialize_demo(settings.database_path)
    demo = tmp_path / "demo" / "anitrace.sqlite3"
    initialize_demo(demo)
    with pytest.raises(ValueError, match="示范"):
        initialize_production(replace(settings, data_dir=demo.parent))
    with pytest.raises(ValueError, match="示范数据库"):
        with TestClient(create_app(settings=replace(settings, data_dir=demo.parent))):
            pass


def test_old_database_upgrade_preserves_raw_title_and_manual_tags(tmp_path):
    path = tmp_path / "old.sqlite3"
    command.upgrade(migration_config(path), "0002_resource_tags")
    database = Database(path)
    try:
        with database.engine.begin() as connection:
            connection.execute(text("INSERT INTO works(id,bangumi_subject_id,name,name_cn,summary,metadata_checked_at,created_at) VALUES(:id,123456,'Keep','保留','','now','now')"), {"id": "4eb8dc8c-9a08-4dbe-a910-4e3ed9e372d8"})
            connection.execute(text("INSERT INTO resource_notes(work_id,source_url,note,source_title,tags,updated_at) VALUES(:id,:url,:note,:title,:tags,'now')"),
                               {"id": "4eb8dc8c-9a08-4dbe-a910-4e3ed9e372d8", "url": "https://example.org/keep", "note": "保留 [sic] [?]", "title": "[Group] 1080p", "tags": json.dumps({"resolution": "720p"})})
            before = connection.execute(text("SELECT * FROM resource_notes")).all()
        command.upgrade(migration_config(path), "head")
        with database.engine.connect() as connection:
            assert connection.execute(text("SELECT * FROM resource_notes")).all() == before
            assert connection.execute(text("SELECT mode FROM instance")).scalar() == "demo"
            assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
    finally:
        database.engine.dispose()


def test_restart_recovery_is_durable_and_queries_never_replay(settings):
    initialize_production(settings)
    database = Database(settings.database_path)
    with database.sessions() as session:
        work_id = add_work(session)
        write = operation(kind="collection_write", state="queued", request_key=str(uuid4()), work_id=work_id,
                          target_status="completed", expected_revision=3, payload_hash="a" * 64)
        read = operation()
        session.add_all([write, read])
        session.commit()
    headers = {"Authorization": f"Bearer {settings.agent_token}"}
    for _ in range(2):
        with TestClient(create_app(settings=settings), headers=headers) as client:
            by_id = client.get(f"/api/v1/operations/{write.id}")
            by_key = client.get(f"/api/v1/operations/by-request-key/{write.request_key}")
            assert by_id.status_code == 200 and by_id.json() == by_key.json()
            assert by_id.json()["state"] == "uncertain" and by_id.json()["finished_at"] is None
            assert by_id.json()["work"]["collection"]["revision"] == 3
            result = client.get(f"/api/v1/operations/{read.id}").json()
            assert result["state"] == "failed" and result["error"]["code"] == "SYNC_INTERRUPTED"
            assert client.get(f"/api/v1/operations/by-request-key/{uuid4()}").status_code == 404
    with database.sessions() as session:
        assert session.get(CollectionSnapshot, work_id).status == "watching"
        assert session.get(CollectionSnapshot, work_id).revision == 3
        assert session.get(Operation, write.id).state == "uncertain"
    database.engine.dispose()


@pytest.mark.parametrize("overrides", [
    {"kind": "invalid"}, {"state": "invalid"}, {"state": "succeeded"}, {"finished_at": "now"},
    {"kind": "collection_write"}, {"request_key": "unexpected"}, {"target_status": "wish"},
])
def test_operation_state_and_shape_constraints(settings, overrides):
    initialize_production(settings)
    database = Database(settings.database_path)
    with database.sessions() as session:
        session.add(operation(**overrides))
        with pytest.raises(IntegrityError):
            session.commit()
    database.engine.dispose()


def test_unique_request_key_foreign_key_and_provider_identity_constraints(settings):
    initialize_production(settings)
    database = Database(settings.database_path)
    with database.sessions() as session:
        work_id = add_work(session)
        key = str(uuid4())
        fields = dict(kind="collection_write", request_key=key, work_id=work_id, target_status="wish", expected_revision=0, payload_hash="a" * 64)
        session.add(operation(**fields))
        session.commit()
        session.add(operation(**fields))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
        session.add(operation(**(fields | {"request_key": str(uuid4()), "work_id": str(uuid4())})))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
        for identity in ("", "0", "01", "name", "1a"):
            session.get(ProviderState, "bangumi").identity = identity
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()
        session.get(ProviderState, "bangumi").identity = "12345"
        session.commit()
    database.engine.dispose()


def test_migration_uses_sqlite_backup_before_upgrade(settings, monkeypatch):
    initialize_production(settings)
    database = Database(settings.database_path)
    with database.sessions() as session:
        session.get(Preference, 1).show_ratings = True
        session.commit()
    # Simulate a newer application head without altering real migration files.
    monkeypatch.setattr(Database, "is_ready", lambda self: False)
    called = []
    def upgrade(config, revision):
        backups = list((settings.data_dir / "backups").glob("*.sqlite3"))
        assert len(backups) == 1
        with sqlite3.connect(backups[0]) as connection:
            assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert connection.execute("SELECT show_ratings FROM preferences").fetchone()[0] == 1
        called.append(revision)
    monkeypatch.setattr(command, "upgrade", upgrade)
    backup = migrate_production(settings)
    assert backup.is_file() and called == ["head"]
    database.engine.dispose()


def test_password_hash_cli_never_overwrites_and_sets_private_permissions(tmp_path, monkeypatch):
    import app.cli as cli
    output = tmp_path / "password-hash"
    responses = iter(["temporary test password", "temporary test password"])
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: next(responses))
    write_password_hash(output)
    assert output.stat().st_mode & 0o777 == 0o600
    assert PasswordHasher().verify(output.read_text().strip(), "temporary test password")
    before = output.read_bytes()
    with pytest.raises(ValueError):
        write_password_hash(output)
    assert output.read_bytes() == before


@pytest.fixture
def configured_env(tmp_path, monkeypatch):
    # Start without inherited deployment configuration. No existing secret is read.
    import os
    for key in list(os.environ):
        if key.startswith("ANITRACE_"):
            monkeypatch.delenv(key)
    encoded = tmp_path / "generated-password-hash"
    encoded.write_text(PasswordHasher().hash("temporary generated password"))
    monkeypatch.setenv("ANITRACE_PUBLIC_ORIGIN", "https://anitrace.example")
    monkeypatch.setenv("ANITRACE_ADMIN_USERNAME", "admin")
    monkeypatch.setenv("ANITRACE_ADMIN_PASSWORD_HASH_FILE", str(encoded))
    monkeypatch.setenv("ANITRACE_DATA_DIR", str(tmp_path / "runtime"))
    return tmp_path


def test_env_defaults_secret_repr_and_no_network(configured_env):
    settings = Settings.from_env()
    assert settings.auth_enabled and settings.secure_cookie and settings.auto_sync
    assert settings.sync_interval_seconds == 900 and settings.trusted_proxy_cidrs == ()
    assert not settings.database_path.exists()
    assert settings.password_hash not in repr(settings)


@pytest.mark.parametrize("key,value", [
    ("ANITRACE_PUBLIC_ORIGIN", "http://anitrace.example"),
    ("ANITRACE_PUBLIC_ORIGIN", "https://user:password@anitrace.example"),
    ("ANITRACE_PUBLIC_ORIGIN", "https://anitrace.example/path"),
    ("ANITRACE_PUBLIC_ORIGIN", "https://anitrace.example:wrong"),
    ("ANITRACE_PUBLIC_ORIGIN", ""), ("ANITRACE_ENV", "staging"),
    ("ANITRACE_ADMIN_USERNAME", ""), ("ANITRACE_ADMIN_PASSWORD_HASH_FILE", "/not-a-real-test-file"),
    ("ANITRACE_TRUSTED_PROXY_CIDRS", "*"), ("ANITRACE_AUTO_SYNC", "maybe"),
    ("ANITRACE_SYNC_INTERVAL_SECONDS", "0"), ("ANITRACE_SYNC_INTERVAL_SECONDS", "x"),
    ("ANITRACE_EMBY_BASE_URL", "http://nas.example"),
])
def test_invalid_config_fails_without_disclosing_values(configured_env, monkeypatch, key, value):
    monkeypatch.setenv(key, value)
    with pytest.raises(ConfigurationError):
        Settings.from_env()


def test_secret_file_validation_and_optional_providers(configured_env, monkeypatch):
    path = configured_env / "generated-agent"
    path.write_text("short")
    monkeypatch.setenv("ANITRACE_AGENT_TOKEN_FILE", str(path))
    with pytest.raises(ConfigurationError):
        Settings.from_env()
    token = secrets.token_urlsafe(32)
    path.write_text(token)
    settings = Settings.from_env()
    assert settings.agent_token == token and token not in repr(settings)
    monkeypatch.setenv("ANITRACE_BANGUMI_TOKEN_FILE", str(path))
    with pytest.raises(ConfigurationError):
        Settings.from_env()
    monkeypatch.setenv("ANITRACE_BANGUMI_USER_AGENT", "test-admin/AniTrace/0.1")
    monkeypatch.setenv("ANITRACE_EMBY_TOKEN_FILE", str(path))
    monkeypatch.setenv("ANITRACE_EMBY_BASE_URL", "http://nas.example/emby")
    assert Settings.from_env().emby_base_url == "http://nas.example/emby"


@pytest.mark.parametrize("peer,forwarded,expected", [
    ("192.0.2.2", "198.51.100.1", "192.0.2.2"),
    ("127.0.0.1", "198.51.100.1", "198.51.100.1"),
    ("127.0.0.1", "spoofed, 198.51.100.1", "198.51.100.1"),
    ("127.0.0.1", "198.51.100.1, 127.0.0.2", "198.51.100.1"),
    ("127.0.0.1", "invalid", "127.0.0.1"),
])
def test_source_ip_trusts_only_configured_proxy_chain(settings, peer, forwarded, expected):
    app = SimpleNamespace(state=SimpleNamespace(settings=replace(settings, trusted_proxy_cidrs=("127.0.0.0/8",))))
    request = Request({"type": "http", "client": (peer, 50000), "app": app, "headers": [(b"x-forwarded-for", forwarded.encode())]})
    assert source_ip(request) == expected


def test_configured_provider_is_not_a_successful_connection(settings):
    initialize_production(settings)
    settings = replace(settings, bangumi_token="synthetic-not-used", bangumi_user_agent="test-admin/AniTrace/0.1")
    with TestClient(create_app(settings=settings), headers={"Authorization": f"Bearer {settings.agent_token}"}) as client:
        item = client.get("/api/v1/integrations").json()[0]
        assert item["configured"] is True and item["state"] == "error" and item["error_code"] == "NOT_CONNECTED"
        assert item["last_success_at"] is None


def test_bangumi_environment_proxy_is_explicit_opt_in(configured_env, monkeypatch):
    assert Settings.from_env().bangumi_use_env_proxy is False
    monkeypatch.setenv('ANITRACE_BANGUMI_USE_ENV_PROXY', 'true')
    assert Settings.from_env().bangumi_use_env_proxy is True
    monkeypatch.setenv('ANITRACE_BANGUMI_USE_ENV_PROXY', 'invalid')
    with pytest.raises(ConfigurationError, match='ANITRACE_BANGUMI_USE_ENV_PROXY'):
        Settings.from_env()


def test_resource_proxy_is_explicit_and_independent(configured_env, monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://environment.example:8888")
    assert Settings.from_env().resource_proxy_url is None
    monkeypatch.setenv("ANITRACE_RESOURCE_PROXY_URL", "http://resource.example:8888")
    settings = Settings.from_env()
    assert settings.resource_proxy_url == "http://resource.example:8888"
    assert settings.bangumi_use_env_proxy is False
    monkeypatch.setenv("ANITRACE_RESOURCE_PROXY_URL", "socks5://unsupported.example:1080")
    with pytest.raises(ConfigurationError, match="ANITRACE_RESOURCE_PROXY_URL"):
        Settings.from_env()
