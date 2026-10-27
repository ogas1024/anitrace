"""H03 browser fixture. Run from backend: uv run python tests/ui_history_fixture.py.

Built frontend at 127.0.0.1:18003; admin / history-ui-fixture (synthetic only).
Every launch creates a new temporary production-identity database. No real HTTP.
"""
from pathlib import Path
import sys
import tempfile
from typing import Literal

from fastapi import Body

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from argon2 import PasswordHasher
import httpx
import uvicorn

from app.config import Settings
from app.db.models import CollectionSnapshot, ProviderState, Work
from app.main import create_app
from app.providers.bangumi import Bangumi
from app.services.portability import import_document, load_document
from app.services.resources import utc_now
from app.static import mount_frontend
from test_watching_actions import Upstream

ROOT = Path(__file__).resolve().parents[2]


def create_fixture():
    directory = Path(tempfile.mkdtemp(prefix='anitrace-h03-ui-'))
    document = load_document(ROOT / 'docs/contracts/export-v1.example.json')
    document['works'][0]['bindings'] = []
    work_id = document['works'][0]['id']
    import_document(document, directory / 'anitrace.sqlite3')
    settings = Settings(data_dir=directory, environment='development',
        public_origin='http://127.0.0.1:18003', admin_username='admin',
        password_hash=PasswordHasher().hash('history-ui-fixture'),
        bangumi_token='synthetic-ui-only', bangumi_user_agent='fixture/AniTrace/0.1', auto_sync=False)
    upstream = Upstream(document['works'][0]['bangumi_subject_id'])
    upstream.episodes[0]['episode']['name_cn'] = '初めての旅 · 再出发'
    upstream.episodes[1]['episode']['name_cn'] = '雨夜与回忆'
    upstream.episodes[2]['episode']['name_cn'] = '番外：旅途的间隙'
    provider = Bangumi('synthetic-ui-only', 'fixture/AniTrace/0.1',
                      transport=httpx.MockTransport(upstream), sleep=lambda _: None)
    app = create_app(settings=settings, bangumi=provider)
    with app.state.database.sessions.begin() as session:
        work = session.get(Work, work_id)
        work.name_cn = '葬送的芙莉莲'
        work.image_url = '/artwork/bangumi/400602.jpg'
        work.metadata_checked_at = utc_now()
        work.summary = '勇者一行的冒险结束后，精灵魔法使芙莉莲踏上一段理解人类与回忆的旅途。此为合成验收资料，不是真实收藏。'
        snap = session.get(CollectionSnapshot, work_id)
        snap.present, snap.status = True, 'completed'
        state = session.get(ProviderState, 'bangumi')
        state.identity, state.last_success_at = '7', utc_now()
        state.error_code = state.error_message = None
        state.config_fingerprint = app.state.collections.fingerprint
    @app.post('/__fixture')
    def control(mode: Literal['reject', 'lost', 'ready', 'external_completed', 'long_title'] = Body(embed=True)):
        if mode in {'reject', 'lost'}:
            upstream.failure = mode
        elif mode == 'ready':
            upstream.failure, upstream.unreadable = None, False
        elif mode == 'external_completed':
            from app.services.bangumi import apply_snapshot
            upstream.status = 2
            with app.state.database.sessions.begin() as session:
                apply_snapshot(session.get(CollectionSnapshot, work_id), 'completed')
        else:
            with app.state.database.sessions.begin() as session:
                work = session.get(Work, work_id)
                work.name_cn = '很长的作品标题与未知海报场景' * 9
                work.image_url = None
        return {'ok': True}

    @app.get('/__fixture')
    def observations():
        return {'upstream_requests': len(upstream.requests), 'upstream_writes': len(upstream.writes)}

    mount_frontend(app, ROOT / 'frontend/dist')
    print(f'Synthetic H03 fixture: http://127.0.0.1:18003/subjects/{work_id}', flush=True)
    print(f'Temporary database: {directory}', flush=True)
    return app


if __name__ == '__main__':
    uvicorn.run(create_fixture(), host='127.0.0.1', port=18003, access_log=False)
