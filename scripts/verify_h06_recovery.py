"""Recover the synthetic JSON downloaded by the H06 browser into fresh databases.

Run with uv run --project backend --frozen python scripts/verify_h06_recovery.py <json>.
Never reads configuration or existing databases; output stays in a new temp directory.
"""
import json
from pathlib import Path
import sqlite3
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))

import httpx
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.portability import (
    backup_database, export_database, import_document, load_document, restore_database,
)


def main():
    source = load_document(Path(sys.argv[1]))
    assert source['format_version'] == 2
    assert len(source['history']['runs']) == 2
    assert any(row['watch_time'].get('value') == '2018' for row in source['history']['records'])
    directory = Path(tempfile.mkdtemp(prefix='anitrace-h06-recovery-'))
    imported, backup, restored = [directory / name for name in ('imported.sqlite3', 'backup.sqlite3', 'restored.sqlite3')]
    import_document(source, imported, dry_run=True)
    assert not imported.exists()
    import_document(source, imported)
    after = export_database(imported)
    for key in ('history', 'works', 'preferences', 'bangumi_user_id'):
        assert after[key] == source[key], key
    # Keep a live connection and actual uncheckpointed WAL pages while backing up.
    connection = sqlite3.connect(imported)
    connection.execute('PRAGMA journal_mode=WAL')
    connection.execute('PRAGMA wal_autocheckpoint=0')
    connection.execute("UPDATE resource_notes SET note='H06 synthetic WAL preservation'")
    connection.commit()
    assert Path(str(imported) + '-wal').stat().st_size > 0
    backup_database(imported, backup)
    restore_database(backup, restored)
    before, after = export_database(imported), export_database(restored)
    before.pop('exported_at'); after.pop('exported_at')
    assert after == before
    with sqlite3.connect(restored) as db:
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
    connection.close()

    def reject(*_args, **_kwargs):
        raise AssertionError('Recovery must not access any external service')

    httpx.HTTPTransport.handle_request = reject
    settings = Settings(data_dir=directory, public_origin='https://test.example', auto_sync=False,
                        admin_username='admin', password_hash='synthetic-unused', agent_token='r' * 48)
    app = create_app(settings=settings, database_path=restored)
    work = source['history']['runs'][0]['work_id']
    with TestClient(app, base_url=settings.public_origin,
                    headers={'Authorization': 'Bearer ' + settings.agent_token}) as client:
        viewings = client.get(f'/api/v1/works/{work}/viewings')
        assert viewings.status_code == 200 and viewings.json()['total'] == 3
        current = client.get(f'/api/v1/works/{work}/watching').json()['current_run']
        assert current and current['state'] == 'active'
        timeline = client.get('/api/v1/timeline', params={'from_date': '2018-01-01', 'to_date': '2018-12-31'})
        assert timeline.status_code == 200 and any(row['watch_time'].get('value') == '2018' for row in timeline.json()['items'])
    print(json.dumps({'passed': True, 'json_semantics_preserved': True, 'wal_restore_preserved': True,
                      'restored_viewings': 3, 'restored_current_run': 'active', 'external_http_requests': 0}))


if __name__ == '__main__':
    main()
