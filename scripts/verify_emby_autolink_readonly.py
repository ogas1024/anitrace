"""Verify #9 against real metadata, with GET-only providers and a fresh temp DB.

Run using an existing explicit Emby environment. Never load a production DB,
discover credentials, print upstream payloads, or enable background sync.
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

from fastapi.testclient import TestClient

from app.config import Settings, read_secret, service_url
from app.main import create_app
from app.providers.bangumi import Bangumi
from app.providers.emby import Emby
from app.services.media_matching import day, episode_range, search_names
from app.services.portability import import_document, load_document

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    report = {'passed': False, 'subject_id': 909, 'checks': {}, 'environment':
              'real Emby and public Bangumi; current source; isolated temporary DB'}
    calls = Counter()
    emby = bangumi = None
    phase = 'configuration'
    try:
        base = service_url(os.environ.get('ANITRACE_EMBY_BASE_URL'), 'EMBY')
        token = read_secret(os.environ.get('ANITRACE_EMBY_TOKEN_FILE'), 'EMBY')
        if not base or not token:
            raise ValueError('Explicit Emby configuration required')
        libraries = tuple(x.strip() for x in os.environ.get('ANITRACE_EMBY_LIBRARY_IDS', '').split(',') if x.strip())
        emby = Emby(base, token, libraries)
        expected = emby.client.base_url

        def emby_guard(request):
            assert request.method == 'GET'
            assert (request.url.scheme, request.url.host, request.url.port) == (expected.scheme, expected.host, expected.port)
            assert request.url.path.startswith(expected.path)
            relative = request.url.path.removeprefix(expected.path)
            assert relative in {'System/Info', 'Library/MediaFolders', 'Items'} or re.fullmatch(
                r'Items/[A-Za-z0-9_-]+/Ancestors|Users/[A-Za-z0-9_-]+/Items/[A-Za-z0-9_-]+', relative)
            assert sum(calls.values()) < 200
            calls['emby_GET'] += 1

        emby.client.event_hooks['request'] = [emby_guard]
        def emby_response(response):
            response.read()
            if response.is_success and response.request.url.path.endswith('/Items'):
                payload = response.json()
                rows = payload.get('Items', [])
                pages = report.setdefault('page_diagnostics', {'pages': 0, 'nonempty_zero_count_pages': 0})
                pages['pages'] += 1
                pages['nonempty_zero_count_pages'] += int(bool(rows) and payload.get('TotalRecordCount') == 0)
        emby.client.event_hooks['response'] = [emby_response]
        # This token only opens the local metadata capability gate. No upstream
        # Authorization is sent: the subject and episode endpoints are public.
        bangumi = Bangumi('public-metadata-only', 'ogas/AniTrace/0.1.0 (issue-9 readonly acceptance)',
            use_env_proxy=os.environ.get('ANITRACE_BANGUMI_USE_ENV_PROXY', 'false').lower() == 'true')
        bangumi.client.headers.pop('Authorization', None)

        def bangumi_guard(request):
            assert request.method == 'GET' and request.url.scheme == 'https' and request.url.host == 'api.bgm.tv'
            assert request.url.path in {'/v0/subjects/909', '/v0/episodes'}
            assert 'Authorization' not in request.headers
            assert sum(calls.values()) < 200
            calls['public_bangumi_GET'] += 1

        bangumi.client.event_hooks['request'] = [bangumi_guard]
        phase = 'public_identity'
        subject = bangumi.subject(909)
        assert subject.type == 2 and subject.name == 'とらドラ！'
        chapters = bangumi.episodes(909, collected=False, include_dates=True)
        regular = [c for c in chapters if c['episode_type'] == 0]
        assert len(regular) == 25
        report['checks']['public_identity'] = {'passed': True, 'regular_chapters': len(regular),
            'dated_regular_chapters': sum(day(c.get('air_date')) is not None for c in regular)}
        phase = 'actual_media'
        server, allowed = emby.server(), emby.libraries()
        series = {}
        for name in search_names(subject):
            for row in emby.search(allowed, name):
                if row.Type == 'Series':
                    series[row.Id] = row
        diagnostics = []
        for row in series.values():
            for season in emby.seasons(row.Id):
                episodes = emby.episodes(season.Id)
                bounds = episode_range(chapters, episodes, season.IndexNumber)
                diagnostics.append({'season': season.IndexNumber, 'tmdb_present': bool(row.tmdb),
                    'episodes': len(episodes), 'actual_episodes': sum(e.actual is True for e in episodes),
                    'dated_episodes': sum(day(e.PremiereDate) is not None for e in episodes),
                    'matched_range': list(bounds) if bounds else None})
        report['checks']['actual_media'] = {'series_candidates': len(series), 'seasons': diagnostics,
            'readable_libraries': len(allowed)}
        phase = 'temporary_application'
        with tempfile.TemporaryDirectory(prefix='anitrace-issue9-db-') as temporary:
            directory = Path(temporary)
            directory.chmod(0o700)
            document = load_document(ROOT / 'docs/contracts/export-v1.example.json')
            work = document['works'][0]
            work['bangumi_subject_id'] = subject.id
            work['metadata'].update(name=subject.name, name_cn=subject.name_cn, air_date=subject.date)
            work['bindings'] = []
            work['collection']['status'] = 'completed'
            import_document(document, directory / 'anitrace.sqlite3')
            settings = Settings(data_dir=directory, public_origin='https://test.example', admin_username='admin',
                password_hash='synthetic-unused', agent_token='r' * 48, auto_sync=False,
                bangumi_token='public-metadata-only', emby_base_url=base, emby_token=token,
                emby_library_ids=libraries, emby_watch_server_id=server.Id,
                emby_watch_user_id=os.environ.get('ANITRACE_EMBY_WATCH_USER_ID'))
            app = create_app(settings=settings, emby=emby, bangumi=bangumi)
            with TestClient(app, base_url=settings.public_origin,
                            headers={'Authorization': 'Bearer ' + settings.agent_token}) as client:
                def api(method, path, **kwargs):
                    response = client.request(method, '/api/v1' + path, **kwargs)
                    if not response.is_success:
                        raise RuntimeError(response.json().get('error', {}).get('code', 'LOCAL_HTTP_FAILED'))
                    return response.json()

                phase = 'automatic_link'
                result = api('POST', '/media/auto-link', json={})
                report['checks']['automatic_link'] = {'linked': result['linked'], 'remaining': result['remaining'],
                    'candidate_counts': [len(row['candidates']) for row in result['items']],
                    'error_codes': [row['error_code'] for row in result['items']]}
                assert result['linked'] == 1
                detail = api('GET', f"/works/{work['id']}")
                binding, = detail['bindings']
                assert (binding['kind'], binding['season_number'], binding['episode_start'], binding['episode_end']) == ('season', 1, 1, 25)
                assert binding['tmdb_id'] and binding['emby_item_id'] in {
                    s.Id for row in series.values() for s in emby.seasons(row.Id) if s.IndexNumber == 1}
                report['checks']['automatic_link'].update(passed=True, season=1, episode_start=1, episode_end=25)
                phase = 'repeat_and_refresh'
                assert api('POST', '/media/auto-link', json={})['items'] == []
                refresh = api('POST', '/sync/emby', json={})
                app.state.media.executor.submit(lambda: None).result(timeout=60)
                operation = api('GET', '/operations/' + refresh['id'])
                assert operation['state'] == 'succeeded'
                detail_after = api('GET', f"/works/{work['id']}")
                assert detail_after['bindings'] == detail['bindings']
                assert detail_after['media']['state'] == 'present'
                assert detail_after['collection']['status'] == 'completed'
                assert detail_after['resource'] == detail['resource']
                assert api('GET', f"/works/{work['id']}/emby-watch-mappings") == []
                assert api('GET', '/timeline')['total'] == 0
                assert api('GET', '/emby/evidence')['total'] == 0
                report['checks']['repeat_and_refresh'] = {'passed': True, 'media_state': 'present',
                    'existing_binding_preserved': True, 'collection_and_resource_preserved': True,
                    'history_created': 0, 'chapter_mappings_created': 0, 'evidence_created': 0}
        report['passed'] = True
    except Exception as error:
        report['failed_phase'] = phase
        report['error_code'] = getattr(error, 'code', type(error).__name__)
        # Do not print exception messages, identifiers, upstream bodies or headers.
    finally:
        if bangumi is not None:
            bangumi.close()
        if emby is not None:
            emby.close()
        report['outbound'] = dict(calls) | {'remote_writes': 0}
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
        print(json.dumps(report, ensure_ascii=False))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
