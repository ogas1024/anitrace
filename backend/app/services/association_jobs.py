"""Persistent schedules for independent local media and TMDB association jobs."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import logging
import threading

import httpx
from sqlalchemy import select, text, update

from app.api.errors import ApiError
from app.db.models import AssociationJob, CollectionSnapshot, MediaBinding, Operation, ProviderState, Work
from app.providers.tmdb import public_mapping, search, work_target
from app.services.resources import utc_now

logger = logging.getLogger('uvicorn.error.anitrace.association')


class AssociationJobs:
    def __init__(self, media):
        self.media = media
        self.sessions = media.database.sessions
        self.executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix='association')
        self.stop = threading.Event()
        self.worker = None

    def start(self):
        if not self.media.database.is_ready():
            return
        with self.sessions.begin() as db:
            db.execute(update(AssociationJob).where(AssociationJob.state == 'running').values(
                state='failed', message='服务重启中断了任务。已有结果保留。'))
        if self.media.settings.auto_sync:
            self.worker = threading.Thread(target=self.schedule, name='association-scheduler', daemon=True)
            self.worker.start()

    def schedule(self):
        while not self.stop.is_set():
            try:
                for kind in ('tmdb', 'emby'):
                    if kind == 'emby' and not self.media.settings.emby_token:
                        continue
                    self.enqueue(kind, scheduled=True)
            except Exception:
                logger.exception('association scheduler failed')
            self.stop.wait(60)

    def enqueue(self, kind, *, scheduled=False):
        if kind == 'emby' and not self.media.settings.emby_token:
            raise ApiError(409, 'NOT_CONFIGURED', '请先配置 Emby 连接。')
        with self.sessions.begin() as db:
            db.execute(text('BEGIN IMMEDIATE'))
            job = db.get(AssociationJob, kind)
            if job.state == 'running':
                return
            rotated = False
            if scheduled and kind == 'emby':
                provider = db.get(ProviderState, 'emby')
                if provider.error_code == 'PROVIDER_AUTH_FAILED':
                    if provider.config_fingerprint == self.media.fingerprint:
                        return
                    rotated = True
            if scheduled and job.attempted_at and not rotated:
                due = datetime.fromisoformat(job.attempted_at) + timedelta(days=job.interval_days)
                if datetime.now(timezone.utc) < due:
                    return
            job.state, job.attempted_at, job.message = 'running', utc_now(), None
        self.executor.submit(self.run, kind)

    def run(self, kind):
        try:
            message = self.scan_tmdb() if kind == 'tmdb' else self.scan_media()
            state = 'succeeded'
        except ApiError as error:
            state, message = 'failed', error.message
        except Exception as error:
            logger.error('association failed kind=%s error=%s', kind, type(error).__name__)
            state, message = 'failed', '任务未完成，已保留上次结果。'
        with self.sessions.begin() as db:
            job = db.get(AssociationJob, kind)
            job.state, job.message = state, message
            if state == 'succeeded':
                job.succeeded_at = utc_now()

    def scan_media(self):
        refresh_key = self.media.enqueue_sync()
        # A credential change should clear the previous authentication failure
        # before spending time discovering new works or reading Bangumi.
        self.media.executor.submit(lambda: None).result()
        with self.sessions() as db:
            refresh = db.get(Operation, refresh_key)
            if refresh.error_code in {'PROVIDER_AUTH_FAILED', 'IDENTITY_CHANGED', 'RATE_LIMITED'}:
                raise ApiError(503, 'SYNC_FAILED', refresh.error_message)
        link_key = self.media.linking.enqueue()['id']
        self.media.executor.submit(lambda: None).result()
        with self.sessions() as db:
            for key in (link_key, refresh_key):
                operation = db.get(Operation, key)
                if operation.state != 'succeeded':
                    raise ApiError(503, 'SYNC_FAILED', operation.error_message or '媒体核对未完成。')
            link = db.get(Operation, link_key).result_body['preview']
            refresh = db.get(Operation, refresh_key).result_body['media_summary']
            return f"新增关联 {link['linked']} 部，复查 {refresh['checked_targets']} 个目标。"

    def scan_tmdb(self):
        with self.sessions.begin() as db:
            enabled = db.get(AssociationJob, 'tmdb').search_enabled
            bound = set(db.scalars(select(MediaBinding.work_id).where(MediaBinding.tmdb_id.is_not(None))))
            works = list(db.scalars(select(Work).join(CollectionSnapshot).where(CollectionSnapshot.present.is_(True))
                                    .order_by(Work.tmdb_checked_at.asc().nulls_first(), Work.id)))
            mapping = public_mapping()
            updated = 0
            for work in works:
                target = mapping.get(work.bangumi_subject_id)
                if target != work.tmdb_mapping_target:
                    work.tmdb_mapping_target = target
                    updated += 1
        missing = [work for work in works if work.id not in bound and not work_target(work)]
        found = 0
        if enabled:
            token = self.media.settings.tmdb_token
            if not token:
                raise ApiError(409, 'NOT_CONFIGURED', '尚未配置 TMDB 读取凭据。')
            with httpx.Client(base_url='https://api.themoviedb.org', headers={'Authorization': f'Bearer {token}'},
                              timeout=6, trust_env=False, follow_redirects=False) as client:
                for work in missing[:25]:
                    if self.stop.is_set():
                        raise ApiError(503, 'INTERRUPTED', '任务已中断。')
                    try:
                        target, suggestions = search(client, work)
                    except httpx.HTTPStatusError as error:
                        raise ApiError(502, 'UPSTREAM_ERROR', f'TMDB 返回 HTTP {error.response.status_code}，稍后可重试。') from None
                    with self.sessions.begin() as db:
                        current = db.get(Work, work.id)
                        if current and not work_target(current) and (current.name, current.name_cn, current.air_date) == (work.name, work.name_cn, work.air_date):
                            current.tmdb_search_target = target
                            current.tmdb_suggestions = None if target else suggestions
                            current.tmdb_checked_at = utc_now()
                            found += int(target is not None)
        linked = len(works) - len(missing) + found
        return f'已核对 {len(works)} 部收藏，{linked} 部有 TMDB 链接，更新 {updated + found} 部映射，{len(works) - linked} 部待补全。'

    def close(self):
        self.stop.set()
        if self.worker:
            self.worker.join()
        self.executor.shutdown(wait=True)
