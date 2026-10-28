"""Explicit real Emby acceptance. Run from backend with existing config sourced.

Only GET to configured Emby and public Bangumi metadata. New private temporary
database, synthetic AniTrace auth, no private payloads or identifiers in output.
"""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))

import httpx
from fastapi.testclient import TestClient

from app.config import Settings, read_secret, service_url
from app.db.models import WatchEpisode
from app.main import create_app
from app.providers.emby import Emby
from app.services.portability import import_document, load_document

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--user-name', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    report = {'environment': 'real Emby read-only; new private temporary AniTrace database',
              'passed': False, 'checks': {}, 'outbound': {}}
    provider = public = None
    phase = 'configuration'
    calls = Counter()
    try:
        base = service_url(os.environ.get('ANITRACE_EMBY_BASE_URL'), 'EMBY')
        token = read_secret(os.environ.get('ANITRACE_EMBY_TOKEN_FILE'), 'EMBY')
        if not base or not token:
            raise ValueError('Missing explicit Emby configuration')
        libraries = tuple(x.strip() for x in os.environ.get('ANITRACE_EMBY_LIBRARY_IDS', '').split(',') if x.strip())
        provider = Emby(base, token, libraries)
        expected = provider.client.base_url

        def guard(request):
            assert request.method == 'GET'
            assert (request.url.scheme, request.url.host, request.url.port) == (expected.scheme, expected.host, expected.port)
            relative = request.url.path.removeprefix(expected.path)
            assert request.url.path.startswith(expected.path)
            assert relative in {'System/Info', 'Library/MediaFolders', 'Users/Query', 'Items'} or re.fullmatch(r'Items/[A-Za-z0-9_-]+/Ancestors|Users/[A-Za-z0-9_-]+/Items/[A-Za-z0-9_-]+', relative)
            assert sum(calls.values()) < 220
            calls['emby_GET'] += 1

        provider.client.event_hooks['request'] = [guard]
        phase = 'identity_and_scope'
        server = provider.server()
        allowed = provider.libraries()
        users = provider.read('Users/Query', {'StartIndex': 0, 'Limit': 50})
        matches = [row for row in users['Items'] if row.get('Name') == args.user_name and not row.get('Policy', {}).get('IsDisabled', False)]
        assert len(matches) == 1, 'Selected user must be uniquely readable'
        user = matches[0]['Id']
        report['checks']['identity_and_scope'] = {'passed': True, 'readable_libraries': len(allowed), 'selected_user_unique': True}
        phase = 'public_chapter_identity'
        public = httpx.Client(headers={'User-Agent': 'ogas/AniTrace/0.1.0 (readonly acceptance)'},
                              timeout=httpx.Timeout(15, connect=5), follow_redirects=False, trust_env=False)

        def public_guard(request):
            assert request.method == 'GET' and request.url.host == 'api.bgm.tv' and request.url.scheme == 'https'
            assert request.url.path == '/v0/episodes'
            calls['public_bangumi_GET'] += 1

        public.event_hooks['request'] = [public_guard]
        response = public.get('https://api.bgm.tv/v0/episodes', params={'subject_id': 55770, 'type': 0, 'limit': 100, 'offset': 0})
        response.raise_for_status()
        chapters = response.json()['data']
        chapter = [row for row in chapters if row['type'] == 0 and row['sort'] == 1]
        assert len(chapter) == 1
        chapter = chapter[0]
        report['checks']['public_chapter_identity'] = {'passed': True, 'subject_id': 55770, 'chapter_type': 0, 'chapter_sort': 1}
        phase = 'temporary_application'
        directory = Path(tempfile.mkdtemp(prefix='anitrace-real-emby-'))
        directory.chmod(0o700)
        document = load_document(ROOT / 'docs/contracts/export-v1.example.json')
        work = document['works'][0]
        work['bangumi_subject_id'] = 55770
        work['metadata'].update(name='進撃の巨人', name_cn='进击的巨人')
        work['bindings'] = []
        import_document(document, directory / 'anitrace.sqlite3')
        settings = Settings(data_dir=directory, public_origin='https://test.example', admin_username='admin',
            password_hash='synthetic-unused', agent_token='r' * 48, auto_sync=False,
            emby_base_url=base, emby_token=token, emby_library_ids=libraries,
            emby_watch_server_id=server.Id, emby_watch_user_id=user)
        app = create_app(settings=settings, emby=provider)
        with app.state.database.sessions.begin() as session:
            session.add(WatchEpisode(episode_id=chapter['id'], work_id=work['id'], episode_type=0,
                sort=1, name=chapter['name'], name_cn=chapter.get('name_cn', '')))
        with TestClient(app, base_url=settings.public_origin, headers={'Authorization': 'Bearer ' + settings.agent_token}) as client:
            def api(method, path, **kwargs):
                result = client.request(method, '/api/v1' + path, **kwargs)
                if not result.is_success:
                    raise RuntimeError(result.json().get('error', {}).get('code', 'LOCAL_HTTP_FAILED'))
                return result.json()

            phase = 'actual_season_and_media'
            candidates = api('GET', '/media/candidates', params={'work_id': work['id'], 'q': '进击的巨人'})
            series = [row for row in candidates['items'] if row['kind'] == 'series' and row['tmdb_id'] == '1429']
            assert len(series) == 1
            seasons = api('GET', f"/media/series/{series[0]['item_id']}/seasons")
            season = [row for row in seasons['items'] if row['season_number'] == 1]
            assert len(season) == 1
            api('PUT', f"/works/{work['id']}/bindings", json={'targets': [{'kind': 'season', 'emby_item_id': season[0]['item_id']}]})
            items = api('GET', f"/works/{work['id']}/emby-watch-items")['items']
            first = [row for row in items if row['index'] == 1 and row['index_end'] in {None, 1}]
            assert len(first) == 1
            visible = provider.user_item(user, first[0]['item_id'])
            report['checks']['actual_season_and_media'] = {'passed': True, 'season': 1, 'actual_media_count': len(items),
                'selected_media_is_episode': visible.Type == 'Episode', 'actual_identity_confirmed': visible.actual is True,
                'user_summary_present': visible.UserData is not None,
                'summary_fields_present': [] if visible.UserData is None else sorted(visible.UserData.model_fields_set)}
            phase = 'watch_mapping_and_preview'
            api('PUT', f"/works/{work['id']}/emby-watch-mappings", json={
                'item_id': first[0]['item_id'], 'episode_ids': [chapter['id']], 'expected_revision': 0})
            preview = api('POST', '/history/imports', json={'source': 'emby', 'mode': 'preview'})
            api('GET', f"/history/imports/{preview['preview_id']}")
            status = api('GET', '/emby/watching')
            assert not status['enabled'] and not status['webhook_configured']
            assert api('GET', '/timeline')['total'] == 0
            assert api('GET', '/emby/evidence')['total'] == 0
            report['checks']['watch_mapping_and_preview'] = {'passed': True, 'temporary_mappings': 1,
                'preview_candidates': preview['total'], 'history_created': 0, 'evidence_created': 0,
                'collection_enabled': status['enabled'], 'webhook_configured': status['webhook_configured']}
        report['passed'] = True
    except Exception as error:
        report['failed_phase'] = phase
        report['error_code'] = getattr(error, 'code', type(error).__name__)
        # Never serialize exception messages, requests, headers or real responses.
    finally:
        if public is not None:
            public.close()
        if provider is not None:
            provider.close()
        report['outbound'] = dict(calls) | {'remote_writes': 0}
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
        print(json.dumps(report, ensure_ascii=False))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
