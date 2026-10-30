"""Read-only real multiseason acceptance; mutations stay in an isolated DB.

Explicit configured secret mounts are consumed internally and never printed.
Production collection data is exported read-only. Only requested public subject
metadata and authorized Emby metadata GETs can leave this process.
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
from sqlalchemy import select

from app.config import Settings, read_secret
from app.db.models import CollectionSnapshot
from app.main import create_app
from app.providers.bangumi import Bangumi
from app.providers.emby import Emby
from app.services.portability import export_database, import_document

# Public subject identities, not assumptions about matching season numbers.
EXPECTED = {55770: (1,1,25), 118335: (2,1,12), 217300: (3,1,12),
    263750: (3,13,22), 331752: (4,17,28), 376739: (1,1,1)}
MANUAL = {285666,415779,110049}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', type=Path, required=True)
    args = parser.parse_args()
    emby = Emby(os.environ['ANITRACE_EMBY_BASE_URL'], read_secret(os.environ['ANITRACE_EMBY_TOKEN_FILE'], 'EMBY'),
        tuple(x for x in os.environ.get('ANITRACE_EMBY_LIBRARY_IDS', '').split(',') if x))
    bgm = Bangumi('public-metadata-only', 'ogas/AniTrace/0.3.1 (multiseason readonly acceptance)',
        use_env_proxy=os.environ.get('ANITRACE_BANGUMI_USE_ENV_PROXY','false').lower() == 'true')
    bgm.client.headers.pop('Authorization', None)
    calls = Counter()
    allowed = set(EXPECTED) | MANUAL
    def guard(request):
        assert request.method == 'GET'
        assert sum(calls.values()) < 600
        if request.url.host == 'api.bgm.tv':
            assert 'Authorization' not in request.headers
            assert request.url.path == '/v0/episodes' and int(request.url.params['subject_id']) in allowed or re.fullmatch(
                '/v0/subjects/(' + '|'.join(map(str,allowed)) + ')',request.url.path)
            calls['public_bangumi_GET'] += 1
        else:
            expected = emby.client.base_url
            assert (request.url.scheme,request.url.host,request.url.port) == (expected.scheme,expected.host,expected.port)
            path = request.url.path.removeprefix(expected.path)
            assert path in {'System/Info','Library/MediaFolders','Items'}
            calls['emby_GET'] += 1
    emby.client.event_hooks['request'] = [guard]
    bgm.client.event_hooks['request'] = [guard]
    try:
        document = export_database(args.database)
        targets = {w['bangumi_subject_id']:w for w in document['works'] if w['bangumi_subject_id'] in allowed}
        assert set(targets) == allowed, 'Expected real collected subjects are missing'
        with tempfile.TemporaryDirectory(prefix='anitrace-season-acceptance-') as temporary:
            directory = Path(temporary);directory.chmod(0o700)
            import_document(document,directory/'anitrace.sqlite3')
            settings = Settings(data_dir=directory,public_origin='https://fixture.invalid',auto_sync=False,
                admin_username='admin',password_hash='synthetic-unused',agent_token='s'*48,
                bangumi_token='public-metadata-only',emby_base_url=str(emby.client.base_url),emby_token='synthetic-unused',
                emby_library_ids=emby.library_ids,emby_watch_server_id=os.environ.get('ANITRACE_EMBY_WATCH_SERVER_ID'),
                emby_watch_user_id=os.environ.get('ANITRACE_EMBY_WATCH_USER_ID'))
            app = create_app(settings=settings,emby=emby,bangumi=bgm)
            with TestClient(app,base_url=settings.public_origin,headers={'Authorization':'Bearer '+settings.agent_token}) as client:
                # Scope one verification to the user's reported franchise. Other
                # production bindings remain in the copy to test conflicts.
                with app.state.database.sessions.begin() as session:
                    selected = {w['id'] for w in targets.values()}
                    for row in session.scalars(select(CollectionSnapshot)):
                        if row.work_id not in selected:
                            row.present = False
                            row.status = None
                before = export_database(directory/'anitrace.sqlite3')
                accepted = client.post('/api/v1/media/auto-link',json={})
                assert accepted.status_code == 202
                app.state.media.executor.submit(lambda:None).result(timeout=300)
                job = client.get('/api/v1/media/auto-link/'+accepted.json()['id']).json()
                assert job['state'] == 'succeeded', job.get('error')
                outcomes = []
                for sid,work in targets.items():
                    result = client.get('/api/v1/works/'+work['id']).json()
                    bindings = result['bindings']
                    compact = [(b['season_number'],b['episode_start'],b['episode_end']) for b in bindings]
                    if sid in EXPECTED:
                        assert compact == [EXPECTED[sid]], (sid,compact)
                    else:
                        assert bindings == work['bindings'], 'Unproven relationship changed'
                    outcomes.append(dict(subject_id=sid,bindings=compact,retained_for_confirmation=sid in MANUAL))
                after = export_database(directory/'anitrace.sqlite3')
                assert before['history'] == after['history'] and before['preferences'] == after['preferences']
                by_id = {w['id']:w for w in after['works']}
                for work in before['works']:
                    current = by_id[work['id']]
                    assert current['resource'] == work['resource'] and current['collection'] == work['collection']
                    if work['bindings'] or work['id'] not in selected:
                        assert current['bindings'] == work['bindings']
                report = dict(passed=True,production_mutations=0,scoped_collected_subjects=len(targets),
                    media_scanned=job['media_scanned'],works_checked=job['works_checked'],newly_linked=job['preview']['linked'],
                    outcomes=outcomes,existing_bindings_history_resources_collections_preserved=True,
                    outbound=dict(calls),remote_writes=0)
                print(json.dumps(report,ensure_ascii=False))
    finally:
        emby.close();bgm.close()


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print(json.dumps(dict(passed=False,error_code=getattr(error,'code',type(error).__name__))))
        raise SystemExit(1)
