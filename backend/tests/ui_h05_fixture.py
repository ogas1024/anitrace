"""Isolated H05 browser app; synthetic Emby and Bangumi, never real credentials."""
from pathlib import Path
import sys
from dataclasses import replace
import httpx
import uvicorn
from sqlalchemy import select
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ui_history_fixture import create_fixture
from test_emby_watching import WatchingServer, payload
from app.api.emby_watch_schemas import MappingInput, PreferenceInput, EventInput
from app.api.schemas import BindingInput
from app.db.models import Work
from app.providers.emby import Emby


def create_h05_fixture():
    app = create_fixture(port=18006)
    settings = replace(app.state.settings, emby_base_url='http://emby.invalid', emby_token='synthetic-emby',
        emby_watch_server_id='server-A', emby_watch_user_id='user-A', emby_webhook_secret='s'*48)
    app.state.settings = app.state.media.settings = app.state.emby_watching.settings = settings
    upstream = WatchingServer()
    app.state.media.provider = Emby(settings.emby_base_url, settings.emby_token, transport=httpx.MockTransport(upstream.handle))
    with app.state.database.sessions() as s:
        work = s.scalar(select(Work)).id
    app.state.media.replace(work, [BindingInput(kind='season', emby_item_id='s1')])
    service = app.state.emby_watching
    # Episode identities match the synthetic Bangumi fixture.
    episodes = app.state.collections.watching.episodes(work, limit=100, offset=0)
    ep = episodes['items'][0]['episode_id']
    service.save_mapping(work, MappingInput(item_id='ep1', episode_ids=[ep], expected_revision=0))
    service.preferences(PreferenceInput(enabled=True, auto_record=True, sync_episodes=False, expected_revision=0))
    key, _ = service.receive(EventInput.model_validate(payload(600, 600, 'playback.stop')))
    service.process(key)
    @app.post('/__h05/failure')
    def failure():
        upstream.failure = 503
        return {'ok': True}
    @app.post('/__h05/ready')
    def ready():
        upstream.failure = None
        return {'ok': True}
    return app


if __name__ == '__main__':
    uvicorn.run(create_h05_fixture(), host='127.0.0.1', port=18006, access_log=False)
