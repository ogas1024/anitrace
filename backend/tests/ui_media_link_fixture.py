"""Synthetic automatic/media-confirmation UI; every upstream request is local."""
from dataclasses import replace
from datetime import date, timedelta

import httpx
import threading
import uvicorn
from sqlalchemy import select

from app.db.models import CollectionSnapshot, Work
from app.providers.bangumi import Bangumi
from app.services.media_state import fingerprint
from app.services.resources import utc_now
from test_emby import ServerFixture, item
from test_watching_actions import Upstream
from ui_history_fixture import create_fixture


def create_media_link_fixture():
    app = create_fixture(port=18009)
    with app.state.database.sessions.begin() as session:
        work = session.scalar(select(Work))
        work_id, subject = work.id, work.bangumi_subject_id
        work.name_cn, work.name, work.air_date = '龙与虎（合成验收）', 'Toradora fixture', '2008-10-02'
        work.summary = '自动关联的合成验收资料，不是真实收藏或真实 Emby 库。'
        for index, title in enumerate(['同名电影（需确认）', '库外作品（合成）'], start=1):
            key = f'7a159d80-58cd-4eab-9fbc-8c918c6c12d{index}'
            session.add(Work(id=key, bangumi_subject_id=subject + index, name=title, name_cn=title, summary='',
                air_date='2024-01-01', image_url=None, metadata_checked_at=utc_now(), created_at=utc_now()))
            session.flush()
            session.add(CollectionSnapshot(work_id=key, present=True, status='completed', revision=0, missing_runs=0))
    settings = replace(app.state.settings, emby_base_url='http://emby.invalid', emby_token='synthetic-emby',
        emby_watch_server_id='server-A', emby_watch_user_id='user-A')
    app.state.settings = app.state.media.settings = app.state.emby_watching.settings = settings
    app.state.media.fingerprint = fingerprint(settings)
    emby = ServerFixture()
    emby.rows['series']['Name'] = '龙与虎（合成验收）'
    emby.rows['movie']['Name'] = '同名电影（需确认）'
    for index in range(3):
        emby.rows[f'ep{index + 1}'] = item(f'ep{index + 1}', 'Episode', SeasonId='s1', ParentIndexNumber=1,
            IndexNumber=index + 1, PremiereDate=f'{date(2008, 10, 2) + timedelta(days=index * 7)}T00:00:00Z')
    app.state.media.provider = emby.provider()
    upstream = Upstream(subject)
    upstream.episodes = [upstream.chapter(101 + i, 0, i + 1, 0) for i in range(3)]
    for i, row in enumerate(upstream.episodes):
        row['episode']['airdate'] = str(date(2008, 10, 2) + timedelta(days=i * 7))
    def handle(request):
        if request.url.path.startswith('/v0/subjects/'):
            key = int(request.url.path.rsplit('/', 1)[-1])
            title = '龙与虎（合成验收）' if key == subject else '同名电影（需确认）'
            return httpx.Response(200, json=dict(id=key, type=2, name=title, name_cn=title,
                date='2008-10-02', platform='TV' if key == subject else '剧场版'))
        return upstream(request)
    app.state.collections.provider.close()
    app.state.collections.provider = Bangumi(settings.bangumi_token, settings.bangumi_user_agent,
        transport=httpx.MockTransport(handle), sleep=lambda _: None)
    @app.post('/__media/pause')
    def pause():
        emby.block, emby.release, emby.block_timeout = threading.Event(), threading.Event(), 30
        return {'ok': True}
    @app.post('/__media/resume')
    def resume():
        emby.release.set()
        return {'ok': True}
    @app.post('/__media/failure')
    def failure():
        emby.failure = 503
        return {'ok': True}
    @app.post('/__media/ready')
    def ready():
        emby.failure = None
        return {'ok': True}
    @app.post('/__media/observations')
    def observations():
        return {'emby_writes': sum(r.method != 'GET' for r in emby.requests), 'bangumi_writes': len(upstream.writes)}
    return app


if __name__ == '__main__':
    uvicorn.run(create_media_link_fixture(), host='127.0.0.1', port=18009, access_log=False)
