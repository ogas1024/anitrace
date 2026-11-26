import copy
from pathlib import Path
import sqlite3
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select

from app.config import Settings
from app.db.models import LoginSession, Operation, ProviderState
from app.db.session import Database
from app.main import create_app
from app.services.portability import (PortabilityError, backup_database, export_database,
    import_document, load_document, restore_database, validate_document)
from app.static import mount_frontend

EXAMPLE = Path(__file__).resolve().parents[2] / 'docs/contracts/export-v1.example.json'


@pytest.fixture
def document():
    value = load_document(EXAMPLE)
    value['bangumi_user_id'] = 42
    value['works'][0]['resource']['tags']['resolution'] = '720p'
    return value


def semantic(value):
    value = copy.deepcopy(value)
    value.pop('exported_at')
    value['works'].sort(key=lambda work: work['id'])
    for work in value['works']:
        work['bindings'].sort(key=lambda binding: binding['id'])
    return value


def test_roundtrip_preserves_identity_tags_bindings_preferences(tmp_path, document):
    document['preferences']['association_intervals'] = {'emby': 3, 'tmdb': 7}
    first, second = tmp_path / 'first.sqlite3', tmp_path / 'second.sqlite3'
    assert import_document(document, first) == len(document['works'])
    exported = export_database(first)
    import_document(exported, second)
    assert semantic(exported) == semantic(export_database(second)) == semantic(document)
    database = Database(second)
    with database.sessions() as session:
        state = session.get(ProviderState, 'bangumi')
        assert state.identity == str(document['bangumi_user_id'])
        assert state.error_code == 'SYNC_REQUIRED' and state.last_success_at is None
        assert session.scalar(select(Operation)) is None
        assert session.scalar(select(LoginSession)) is None
    database.engine.dispose()


def test_legacy_null_operational_times_and_removed_collection(tmp_path, document):
    resource = document['works'][0]['resource']
    resource.pop('tags'); resource.pop('source_title'); resource['updated_at'] = None
    document['works'][0]['metadata']['checked_at'] = None
    document['works'][0]['collection'].update(present=False, status=None)
    target = tmp_path / 'legacy.sqlite3'
    import_document(document, target)
    restored = export_database(target)['works'][0]
    assert restored['resource']['source_title'] is None
    assert restored['resource']['tags']['resolution'] is None
    assert restored['metadata']['checked_at'] == '1970-01-01T00:00:00Z'
    assert restored['collection']['present'] is False


@pytest.mark.parametrize('case', ['version', 'duplicate_work', 'duplicate_subject', 'duplicate_binding', 'status', 'range', 'url', 'image', 'unknown'])
def test_invalid_document_dry_run_zero_writes(tmp_path, document, case):
    work = document['works'][0]
    if case == 'version': document['format_version'] = 999
    elif case in {'duplicate_work', 'duplicate_subject'}:
        duplicate = copy.deepcopy(work)
        if case == 'duplicate_subject': duplicate['id'] = str(uuid4())
        document['works'].append(duplicate)
    elif case == 'duplicate_binding': work['bindings'].append(copy.deepcopy(work['bindings'][0]))
    elif case == 'status': work['collection']['status'] = None
    elif case == 'range': work['bindings'][0].update(episode_start=12, episode_end=1)
    elif case == 'url': work['resource']['source_url'] = 'https://user:password@example.com/'
    elif case == 'image': work['metadata']['image_url'] = 'https://user:password@example.com/image'
    else: document['token'] = 'should-never-appear'
    with pytest.raises(PortabilityError): import_document(document, tmp_path / 'new.sqlite3', dry_run=True)
    assert list(tmp_path.iterdir()) == []


def test_dry_run_existing_targets_and_limits(tmp_path, document):
    target = tmp_path / 'missing/new.sqlite3'
    assert import_document(document, target, dry_run=True) > 0
    assert not target.parent.exists()
    target = tmp_path / 'existing.sqlite3'; target.write_bytes(b'untouched')
    for dry_run in (True, False):
        with pytest.raises(PortabilityError): import_document(document, target, dry_run=dry_run)
    assert target.read_bytes() == b'untouched'
    raw = tmp_path / 'oversize.json'; raw.write_bytes(b' ' * (20 * 1024 * 1024 + 1))
    with pytest.raises(PortabilityError, match='20 MiB'): load_document(raw)
    raw.write_text('{"format_version":1,"format_version":2}')
    with pytest.raises(PortabilityError, match='重复字段'): load_document(raw)


def test_import_failure_never_publishes_partial_database(tmp_path, document, monkeypatch):
    from app.services import portability
    def fail(*_args): raise OSError('simulated disk failure')
    monkeypatch.setattr(portability, 'publish_database', fail)
    with pytest.raises(OSError): import_document(document, tmp_path / 'new.sqlite3')
    assert list(tmp_path.iterdir()) == []


def test_active_wal_backup_restore_revokes_sessions_never_replays(tmp_path, document):
    source = tmp_path / 'source.sqlite3'; import_document(document, source)
    database = Database(source)
    with database.sessions.begin() as session:
        session.add(LoginSession(token_hash='a'*64, username='test', credential_version='b'*64,
                                 created_at='2026-10-26T00:00:00Z', expires_at='2099-10-26T00:00:00Z'))
        session.add(Operation(id=str(uuid4()), kind='collection_write', state='running',
            request_key=str(uuid4()), work_id=document['works'][0]['id'], target_status='watching',
            expected_revision=0, payload_hash='c'*64, created_at='2026-10-26T00:00:00Z', finished_at=None,
            error_code=None, error_message=None, result_http_status=None, result_body=None))
    connection = sqlite3.connect(source)
    connection.execute('PRAGMA wal_autocheckpoint=0')
    connection.execute("UPDATE resource_notes SET note='active WAL committed human note'")
    connection.commit()
    assert Path(str(source) + '-wal').stat().st_size > 0
    backup = tmp_path / 'backup.sqlite3'
    manifest = backup_database(source, backup)
    assert manifest['database_revision'] == '0011_association_jobs'
    restored = tmp_path / 'restored.sqlite3'; restore_database(backup, restored)
    assert semantic(export_database(restored)) == semantic(export_database(source))
    recovered = Database(restored)
    with recovered.sessions() as session:
        assert session.scalar(select(LoginSession)) is None
        operation = session.scalar(select(Operation))
        assert operation.state == 'uncertain' and operation.error_code == 'RESTORE_UNCERTAIN'
    recovered.engine.dispose(); connection.close(); database.engine.dispose()
    with pytest.raises(PortabilityError): restore_database(backup, restored)
    with backup.open('ab') as stream: stream.write(b'corruption')
    with pytest.raises(PortabilityError, match='SHA-256'): restore_database(backup, tmp_path / 'tampered.sqlite3')
    assert not (tmp_path / 'tampered.sqlite3').exists()


def test_export_api_auth_no_secrets_and_spa_routing(tmp_path, document):
    path = tmp_path / 'anitrace.sqlite3'; import_document(document, path)
    settings = Settings(data_dir=tmp_path, public_origin='https://test.example', admin_username='admin',
                        password_hash='synthetic-credential', agent_token='a'*48, auto_sync=False)
    app = create_app(settings=settings)
    root = tmp_path / 'static'; root.mkdir(); (root / 'assets').mkdir()
    (root / 'index.html').write_text('<html>application</html>')
    (root / 'assets/app.js').write_text('console.log("app")')
    mount_frontend(app, root)
    with TestClient(app, base_url='https://test.example') as client:
        assert client.get('/api/v1/export').status_code == 401
        assert client.get('/api/v1/export', headers={'X-AniTrace-Demo': '1'}).status_code == 401
        response = client.get('/api/v1/export', headers={'Authorization': 'Bearer ' + settings.agent_token})
        assert response.status_code == 200 and response.headers['cache-control'] == 'no-store'
        assert 'attachment' in response.headers['content-disposition']
        assert semantic(validate_document(response.json())) == semantic(document)
        for private in ['token', 'sessions', 'password_hash', 'operations', 'observations']:
            assert private not in response.json()
        for route in ['/', '/login', '/library/watching', '/settings', '/subjects/abc', '/search', '/history']:
            assert client.get(route).status_code == 200
        for route in ['/api/v1/not-real', '/api/not-real', '/assets/missing.js', '/.env', '/unknown']:
            result = client.get(route)
            assert result.status_code == 404 and 'application</html>' not in result.text
        assert client.get('/assets/app.js').status_code == 200
        assert 'immutable' in client.get('/assets/app.js').headers['cache-control']
        assert client.get('/settings').headers['cache-control'] == 'no-cache'
        integrations = client.get('/api/v1/integrations', headers={'Authorization': 'Bearer ' + settings.agent_token}).json()
        assert integrations[0]['has_collection_snapshot'] is True
        assert integrations[0]['error_code'] == 'SYNC_REQUIRED'


def test_restored_pending_write_confirmed_by_fake_without_any_write(tmp_path):
    from dataclasses import replace
    from argon2 import PasswordHasher
    from app.cli import initialize_production
    from test_collections import Fake, sync, put, work
    settings = Settings(data_dir=tmp_path / 'original', public_origin='https://test.example',
        admin_username='admin', password_hash=PasswordHasher().hash('synthetic'),
        agent_token='a'*48, bangumi_token='synthetic', bangumi_user_agent='fixture/AniTrace/0.1.0', auto_sync=False)
    initialize_production(settings)
    fake = Fake()
    app = create_app(settings=settings, bangumi=fake)
    headers = {'Authorization': 'Bearer ' + settings.agent_token}
    with TestClient(app, base_url=settings.public_origin, headers=headers) as client:
        assert sync((app, client, fake))['state'] == 'succeeded'
        fake.write_failure = 'lost'
        result = put(client, work(client))
        assert result.status_code == 202 and len(fake.writes) == 1
        operation_id = result.json()['id']
        backup = tmp_path / 'pending.sqlite3'
        backup_database(settings.database_path, backup)
    target = tmp_path / 'recovered'; target.mkdir()
    restore_database(backup, target / 'anitrace.sqlite3')
    fake.unreadable = False; fake.write_failure = None; fake.writes.clear()
    recovered = create_app(settings=replace(settings, data_dir=target), bangumi=fake)
    with TestClient(recovered, base_url=settings.public_origin, headers=headers) as client:
        assert client.get(f'/api/v1/operations/{operation_id}').json()['state'] == 'uncertain'
        assert sync((recovered, client, fake))['state'] == 'succeeded'
        assert client.get(f'/api/v1/operations/{operation_id}').json()['state'] == 'succeeded'
        assert work(client)['collection']['status'] == 'watching'
        assert fake.writes == []


def test_offline_cli_new_directory_and_dry_run_diagnostics(tmp_path):
    import os
    import subprocess
    import sys
    env = {key: value for key, value in os.environ.items() if not key.startswith('ANITRACE_')}
    def cli(*args):
        return subprocess.run([sys.executable, '-m', 'app.cli', *map(str, args)], env=env, text=True, capture_output=True)
    target = tmp_path / 'anitrace.sqlite3'
    assert cli('import', '--input', EXAMPLE, '--database', target, '--dry-run').returncode == 0
    assert not target.exists()
    assert cli('import', '--input', EXAMPLE, '--database', target).returncode == 0
    output = tmp_path / 'export.json'
    assert cli('export', '--database', target, '--output', output).returncode == 0
    assert load_document(output)['works']
    backup = tmp_path / 'backup.sqlite3'
    assert cli('backup', '--database', target, '--output', backup).returncode == 0
    assert cli('restore', '--input', backup, '--database', tmp_path / 'restored.sqlite3').returncode == 0
    invalid = tmp_path / 'invalid.json'; invalid.write_text('{"format_version": 999}')
    failed = cli('import', '--input', invalid, '--database', tmp_path / 'missing.sqlite3', '--dry-run')
    assert failed.returncode == 1 and 'JSON Schema' in failed.stderr
    assert not (tmp_path / 'missing.sqlite3').exists()


def test_failed_migration_keeps_versioned_backup_and_source(tmp_path, monkeypatch):
    from alembic import command
    from app.cli import migrate_production
    from app.db.session import migration_config
    settings = Settings(data_dir=tmp_path)
    command.upgrade(migration_config(settings.database_path), '0003_p0_foundation')
    with sqlite3.connect(settings.database_path) as connection:
        connection.execute("UPDATE instance SET mode='production'")
    def fail(*_args): raise RuntimeError('injected migration failure')
    monkeypatch.setattr(command, 'upgrade', fail)
    with pytest.raises(RuntimeError): migrate_production(settings)
    backup = next((tmp_path / 'backups').glob('*.sqlite3'))
    import json
    manifest = json.loads(Path(str(backup) + '.manifest.json').read_text())
    assert manifest['database_revision'] == '0003_p0_foundation'
    for path in (backup, settings.database_path):
        with sqlite3.connect(path) as connection:
            assert connection.execute('SELECT version_num FROM alembic_version').fetchone()[0] == '0003_p0_foundation'
            assert connection.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
