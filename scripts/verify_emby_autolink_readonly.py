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
from app.services.media_matching import day, episode_range, search_names, normalized_name
from app.services.portability import import_document, load_document, export_database

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--collection-database', type=Path, help='Explicit read-only collection snapshot; copied into a temporary DB')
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
            assert sum(calls.values()) < 5000
            calls['emby_GET'] += 1
            if request.url.params.get('IncludeItemTypes') == 'Movie,Series' and 'SearchTerm' not in request.url.params and 'Ids' not in request.url.params:
                calls['inventory_pages'] += 1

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
            assert request.url.path == '/v0/episodes' or re.fullmatch(r'/v0/subjects/[1-9][0-9]*', request.url.path)
            assert 'Authorization' not in request.headers
            assert sum(calls.values()) < 5000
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
        inventory = emby.inventory(allowed)
        accepted = {normalized_name(name) for name in search_names(subject)}
        series = {row.Id: row for row in inventory if row.Type == 'Series' and
                  any(normalized_name(name) in accepted for name in (row.Name, row.OriginalTitle) if name)}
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
            'readable_libraries': len(allowed), 'inventory_media_items': len(inventory)}
        phase = 'temporary_application'
        with tempfile.TemporaryDirectory(prefix='anitrace-issue9-db-') as temporary:
            directory = Path(temporary)
            directory.chmod(0o700)
            document = export_database(args.collection_database) if args.collection_database else load_document(ROOT / 'docs/contracts/export-v1.example.json')
            work = next(w for w in document['works'] if w['bangumi_subject_id'] == 909) if args.collection_database else document['works'][0]
            report['checks']['collection_scope'] = {'works': len(document['works']), 'read_only_source': bool(args.collection_database)}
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

                before_timeline = api('GET', '/timeline')['total']
                before_evidence = api('GET', '/emby/evidence')['total']
                before_mappings = api('GET', f"/works/{work['id']}/emby-watch-mappings")
                phase = 'automatic_link'
                scan_pages = calls['inventory_pages']
                def scan():
                    accepted_job = api('POST', '/media/auto-link', json={})
                    app.state.media.executor.submit(lambda: None).result(timeout=900)
                    job = api('GET', '/media/auto-link/' + accepted_job['id'])
                    if job['state'] != 'succeeded':
                        report['checks']['job_failure'] = {'state': job['state'], 'code': (job.get('error') or {}).get('code')}
                    assert job['state'] == 'succeeded'
                    return job
                job = scan()
                result = job['preview']
                report['checks']['automatic_link'] = {'linked': result['linked'],
                    'media_scanned': job['media_scanned'], 'media_total': job['media_total'],
                    'works_checked': job['works_checked'], 'works_total': job['works_total'],
                    'inventory_pages': calls['inventory_pages'] - scan_pages,
                    'pending_confirmation': sum(not row['linked'] and not row['error_code'] for row in result['items']),
                    'error_codes': dict(Counter(row['error_code'] for row in result['items'] if row['error_code']))}
                assert result['linked'] >= 1 and job['media_scanned'] == job['media_total'] == len(inventory)
                detail = api('GET', f"/works/{work['id']}")
                binding, = detail['bindings']
                assert (binding['kind'], binding['season_number'], binding['episode_start'], binding['episode_end']) == ('season', 1, 1, 25)
                assert binding['tmdb_id'] and binding['emby_item_id'] in {
                    s.Id for row in series.values() for s in emby.seasons(row.Id) if s.IndexNumber == 1}
                report['checks']['automatic_link'].update(passed=True, season=1, episode_start=1, episode_end=25)
                phase = 'repeat_and_refresh'
                if not args.collection_database:
                    repeated = scan()
                    assert not any(row['work_id'] == work['id'] for row in repeated['preview']['items'])
                    refresh = api('POST', '/sync/emby', json={})
                    app.state.media.executor.submit(lambda: None).result(timeout=60)
                    operation = api('GET', '/operations/' + refresh['id'])
                    assert operation['state'] == 'succeeded'
                else:
                    report['repeat_scope'] = 'not_run: full-library repeat/refresh covered by offline tests; one real full job only'
                detail_after = api('GET', f"/works/{work['id']}")
                assert detail_after['bindings'] == detail['bindings']
                assert detail_after['media']['state'] == 'present'
                assert detail_after['collection']['status'] == 'completed'
                assert detail_after['resource'] == detail['resource']
                assert api('GET', f"/works/{work['id']}/emby-watch-mappings") == before_mappings
                assert api('GET', '/timeline')['total'] == before_timeline
                assert api('GET', '/emby/evidence')['total'] == before_evidence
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
