"""Fresh enabled Emby browser fixture, never real services. Port 18007."""
from dataclasses import replace
from pathlib import Path
import sys
from typing import Literal

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import Body
import httpx
import uvicorn

from app.api.emby_watch_schemas import MappingInput, PreferenceInput
from app.api.schemas import BindingInput
from app.providers.emby import Emby
from test_emby_watching import WatchingServer, configure_bangumi, payload
from test_history import seed_run, wt
from ui_history_fixture import create_fixture

WORK = '6a159d80-58cd-4eab-9fbc-8c918c6c12d8'


def create_emby_acceptance_fixture():
    app = create_fixture(port=18007)
    settings = replace(app.state.settings, emby_base_url='http://emby.invalid', emby_token='synthetic-emby',
        emby_watch_server_id='server-A', emby_watch_user_id='user-A', emby_webhook_secret='s' * 48)
    app.state.settings = app.state.media.settings = app.state.emby_watching.settings = settings
    emby = WatchingServer()
    app.state.media.provider = Emby(settings.emby_base_url, settings.emby_token, transport=httpx.MockTransport(emby.handle))
    bangumi = configure_bangumi(app, WORK)
    seed_run(app, WORK, start=wt('exact', '2026-09-30T00:00:00Z', 'UTC'))
    app.state.media.replace(WORK, [BindingInput(kind='season', emby_item_id='s1')])
    app.state.collections.watching.episodes(WORK, limit=100, offset=0)
    app.state.emby_watching.save_mapping(WORK, MappingInput(item_id='ep1', episode_ids=[101], expected_revision=0))
    app.state.emby_watching.preferences(PreferenceInput(enabled=True, auto_record=True, sync_episodes=True, expected_revision=0))

    @app.post('/__emby/play')
    async def playback(mode: Literal['complete', 'duplicate', 'weak'] = Body(embed=True)):
        # Exercise the actual source-authenticated HTTP route and BackgroundTasks.
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url='http://127.0.0.1:18007',
                                    headers={'X-AniTrace-Emby-Secret': 's' * 48}) as client:
            seconds = [600] if mode in {'duplicate', 'weak'} else range(0, 601, 60)
            for second in seconds:
                body = payload(second, second, 'playback.start' if second == 0 else 'playback.stop' if second == 600 else 'playback.progress',
                               session='weak-session' if mode == 'weak' else 'complete-session')
                response = await client.post('/api/v1/integrations/emby/events', json=body)
                if response.status_code != 202:
                    return {'status': response.status_code}
        return {'status': 202, **response.json()}

    @app.post('/__emby/failure')
    def unavailable():
        emby.failure = 503
        return {'ok': True}

    @app.post('/__emby/observations')
    def observations():
        return {'emby_requests': len(emby.requests), 'emby_writes': sum(r.method != 'GET' for r in emby.requests),
                'bangumi_writes': len(bangumi.writes), 'bangumi_status': bangumi.status}

    return app


if __name__ == '__main__':
    uvicorn.run(create_emby_acceptance_fixture(), host='127.0.0.1', port=18007, access_log=False)
