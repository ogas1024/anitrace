"""Recover the enabled-Emby browser download and prove replays stay suppressed."""
import json
from pathlib import Path
import sqlite3
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend/tests'))

from fastapi.testclient import TestClient
import httpx

from app.config import Settings
from app.main import create_app
from app.services.portability import backup_database, export_database, import_document, load_document, restore_database
from test_emby_watching import payload


def main():
    source = load_document(Path(sys.argv[1]))
    assert source['history']['emby_mappings'] and source['history']['emby_evidence']
    suppressed = next(row for row in source['history']['records'] if row['source']['kind'] == 'emby' and row['retracted'])
    assert suppressed['watch_time']['value'] == '2018'
    directory = Path(tempfile.mkdtemp(prefix='anitrace-emby-recovery-'))
    imported, backup, restored = [directory / name for name in ('import.sqlite3', 'backup.sqlite3', 'restore.sqlite3')]
    import_document(source, imported)
    assert export_database(imported)['history'] == source['history']
    with sqlite3.connect(imported) as connection:
        connection.execute('PRAGMA journal_mode=WAL')
        connection.execute('PRAGMA wal_autocheckpoint=0')
        connection.execute("UPDATE resource_notes SET note='Emby acceptance WAL preservation'")
        connection.commit()
        assert Path(str(imported) + '-wal').stat().st_size > 0
        before = export_database(imported)
        backup_database(imported, backup)
        restore_database(backup, restored)
        after = export_database(restored)
        for key in ('history', 'works', 'preferences'):
            assert after[key] == before[key], key
        assert after['history'] == source['history']

    def reject(*_args, **_kwargs):
        raise AssertionError('Recovery may not access real external HTTP')

    httpx.HTTPTransport.handle_request = reject
    for target in (imported, restored):
        settings = Settings(data_dir=directory, public_origin='https://test.example', admin_username='admin',
            password_hash='synthetic-unused', agent_token='r' * 48, auto_sync=False,
            emby_base_url='http://emby.invalid', emby_token='synthetic-emby', emby_watch_server_id='server-A',
            emby_watch_user_id='user-A', emby_webhook_secret='s' * 48)
        app = create_app(settings=settings, database_path=target)
        with TestClient(app, base_url=settings.public_origin, headers={'Authorization': 'Bearer ' + settings.agent_token}) as client:
            assert client.get('/api/v1/emby/watching').json()['enabled'] is False
            before = export_database(target)['history']['records']
            response = client.post('/api/v1/integrations/emby/events',
                headers={'Authorization': '', 'X-AniTrace-Emby-Secret': 's' * 48},
                json=payload(600, 600, 'playback.stop', session='complete-session'))
            assert response.status_code == 202 and response.json()['duplicate']
            assert export_database(target)['history']['records'] == before
            assert client.get(f"/api/v1/works/{suppressed['work_id']}/viewings").json()['total'] == 3
    print(json.dumps({'passed': True, 'json_and_wal_history_preserved': True,
        'correction_and_retraction_preserved': True, 'restored_collection_disabled': True,
        'duplicate_does_not_resurrect': True, 'external_http_requests': 0}))


if __name__ == '__main__':
    main()
