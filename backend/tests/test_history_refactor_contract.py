"""Read a frozen old-format sample; never regenerate it from the implementation under test."""
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.providers.bangumi import Bangumi
from app.services.portability import (
    backup_database, export_database, import_document, load_document, restore_database,
)

SAMPLE = Path(__file__).parent / 'fixtures/history-refactor-v2-20261027.json'


@pytest.mark.parametrize('recovery', ['json', 'sqlite'])
def test_frozen_history_preserves_facts_receipts_and_pending_without_remote_replay(tmp_path, recovery):
    document = load_document(SAMPLE)
    original = document['history']
    imported = tmp_path / 'imported.sqlite3'
    import_document(document, imported)
    target = imported
    if recovery == 'sqlite':
        backup = tmp_path / 'backup.sqlite3'
        backup_database(imported, backup)
        target = tmp_path / 'restored.sqlite3'
        restore_database(backup, target)
    assert export_database(target)['history'] == original
    assert {row['watch_time']['precision'] for row in original['records']} == {'exact', 'month', 'year', 'unknown'}
    retracted = [row for row in original['records'] if row['retracted']]
    assert len(retracted) == 1 and retracted[0]['episode_id'] == 102
    assert any(row['episode_id'] == 102 and not row['retracted'] for row in original['records'])
    pending = next(row for row in original['intents'] if row['result_body'] is None)
    assert pending['payload']['action'] == 'set_state' and pending['payload']['status'] == 'completed'
    assert pending['local_result'] == 'pending'
    undo = next(row for row in original['mutations'] if row['result_body']['resume_point']
        and row['result_body']['resume_point']['position_seconds'] == 0)
    anchor = undo['result_body']['resume_point']
    previous = next(row for row in original['intents'] if row['payload']['action'] == 'set_state'
        and row['result_http_status'] == 200)
    requests = []

    def reject_network(request):
        requests.append(request.method)
        raise AssertionError('Import, local reads, and old-key recovery must not contact a provider')

    settings = Settings(data_dir=tmp_path, public_origin='https://test.example',
        admin_username='admin', password_hash='fixture', agent_token='a' * 48, auto_sync=False)
    app = create_app(settings=settings, database_path=target)
    app.state.collections.provider = Bangumi('synthetic', 'fixture/AniTrace/0.1',
        transport=httpx.MockTransport(reject_network), sleep=lambda _: None)
    with TestClient(app, base_url=settings.public_origin,
            headers={'Authorization': 'Bearer ' + settings.agent_token}) as client:
        root = f"/api/v1/works/{pending['work_id']}"
        summary = client.get(root + '/watching').json()
        assert summary['current_run']['id'] == pending['run_id']
        assert summary['resume_point']['id'] == anchor['id'] and summary['resume_point']['position_seconds'] == 0
        observed = client.get(f"/api/v1/operations/by-request-key/{pending['request_key']}").json()
        assert observed['state'] == 'uncertain' and observed['local_result'] == 'pending'
        # A saved receipt is returned even though its original record is now retracted.
        result = client.post(root + '/episode-undo', headers={'Idempotency-Key': undo['request_key']}, json={
            'run_id': anchor['run_id'], 'episode_id': 102,
            'records': [{'id': row['id'], 'revision': row['revision'] - 1} for row in retracted],
        })
        assert result.status_code == undo['result_http_status'] and result.json() == undo['result_body']
        result = client.put(root + '/collection', headers={'Idempotency-Key': previous['request_key']}, json={
            'status': previous['payload']['status'], 'expected_revision': previous['payload']['expected_collection_revision'],
        })
        assert result.status_code == 200 and result.json() == previous['result_body']
        assert export_database(target)['history'] == original
    assert requests == []
