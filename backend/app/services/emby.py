"""Confirmed local relations and read-only observations, serialized per instance."""
from concurrent.futures import ThreadPoolExecutor
import logging
import threading
from uuid import uuid4

from sqlalchemy import delete, select

from app.api.errors import ApiError
from app.api.schemas import CandidatePage, MediaCandidate
from app.db.models import MediaBinding, MediaObservation, Operation, ProviderState
from app.providers.emby import Emby, EmbyError
from app.services.media_state import binding_view, fingerprint
from app.services.resources import require_work, utc_now


def candidate(item, series=None):
    return MediaCandidate(item_id=item.Id, kind={'Movie': 'movie', 'Series': 'series', 'Season': 'season'}[item.Type],
        name=item.Name, year=item.ProductionYear, tmdb_id=series.tmdb if series else item.tmdb,
        season_number=item.IndexNumber if item.Type == 'Season' else None,
        series_item_id=item.SeriesId if item.Type == 'Season' else None,
        match_reason='名称搜索结果，请核对年份与季号' if item.Type != 'Season' else '系列下的具体季，请人工确认')


def observe(item, episodes, start, end):
    if item.Type == 'Movie':
        return 'present' if item.actual is True else 'absent' if item.actual is False else 'unknown'
    uncertain = False
    present = False
    for episode in episodes:
        if episode.actual is False:
            continue
        if episode.ParentIndexNumber is not None and episode.ParentIndexNumber != item.IndexNumber:
            return 'unknown'
        if episode.actual is None:
            uncertain = True
            continue
        if start is not None:
            first = episode.IndexNumber
            last = episode.IndexNumberEnd if episode.IndexNumberEnd is not None else first
            if first is None or last is None or last < first:
                uncertain = True
                continue
            if first > end or last < start:
                continue
        present = True
    # Ambiguous numbering cannot prove a negative; a known intersecting item can prove presence.
    return 'present' if present else 'unknown' if uncertain else 'absent'


class MediaLibrary:
    def __init__(self, database, settings, provider=None):
        self.database, self.settings, self.provider = database, settings, provider
        self.fingerprint = fingerprint(settings)
        self.lock = threading.RLock()
        self.queue_lock = threading.Lock()
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='anitrace-emby')
        self.stop = threading.Event()
        self.worker = None

    def require_provider(self):
        if not self.settings.emby_token or not self.settings.emby_base_url:
            raise ApiError(503, 'NOT_CONFIGURED', '尚未配置 Emby 连接。')
        if self.provider is None:
            self.provider = Emby(self.settings.emby_base_url, self.settings.emby_token, self.settings.emby_library_ids)
        return self.provider

    def context(self):
        provider = self.require_provider()
        server = provider.server()
        with self.database.sessions() as session:
            state = session.get(ProviderState, 'emby')
            changed = state.identity is not None and state.identity != server.Id
            state.identity, state.account_label = server.Id, server.ServerName
            state.error_code = 'IDENTITY_CHANGED' if changed else state.error_code
            # A change invalidates every cached observation even before a full scan.
            session.commit()
        return provider, server, provider.libraries()

    def verify_server(self, provider, server):
        if provider.server().Id != server.Id:
            raise EmbyError('IDENTITY_CHANGED', 'Emby 服务器身份发生变化，请重新关联。', 503)

    def candidates(self, work_id, q, limit, offset):
        with self.database.sessions() as session:
            work = require_work(session, work_id)
            name = q or work.name_cn or work.name
        with self.lock:
            provider, server, libraries = self.context()
            rows = provider.search(libraries, name)
            self.verify_server(provider, server)
            values = [candidate(x) for x in rows]
        return CandidatePage(items=values[offset:offset + limit], total=len(values), limit=limit, offset=offset)

    def seasons(self, item_id, limit, offset):
        with self.lock:
            provider, server, libraries = self.context()
            series = provider.item(item_id, libraries)
            if series is None or series.Type != 'Series':
                raise ApiError(422, 'TARGET_INVALID', '请选择一个可读的 Emby 系列。')
            rows = provider.seasons(series.Id)
            self.verify_server(provider, server)
            values = [candidate(x, series) for x in rows]
        return CandidatePage(items=values[offset:offset + limit], total=len(values), limit=limit, offset=offset)

    def target(self, provider, libraries, item_id, kind):
        item = provider.item(item_id, libraries)
        if item is None:
            return None, None
        if item.Type != ('Movie' if kind == 'movie' else 'Season'):
            raise ApiError(422, 'TARGET_INVALID', '只能关联电影或具体季。')
        if kind == 'movie':
            return item, item.tmdb
        # ParentId can refer to a physical directory rather than the logical
        # series. SeriesId and the scoped season listing establish identity.
        if item.IndexNumber is None or not item.SeriesId:
            raise EmbyError('TARGET_UNREADABLE', '季号或所属系列不可确认。')
        series = provider.item(item.SeriesId, libraries)
        if not series or series.Type != 'Series':
            raise EmbyError('TARGET_UNREADABLE', '季所属系列不可确认。')
        return item, series.tmdb

    def replace(self, work_id, targets):
        with self.lock:
            with self.database.sessions() as session:
                require_work(session, work_id)
            rows = []
            if targets:
                provider, server, libraries = self.context()
                for value in targets:
                    item, tmdb = self.target(provider, libraries, value.emby_item_id, value.kind)
                    if item is None:
                        raise ApiError(422, 'TARGET_INVALID', '关联目标不存在，请重新搜索。')
                    rows.append(MediaBinding(id=str(uuid4()), work_id=work_id, kind=value.kind,
                        emby_server_id=server.Id, emby_item_id=item.Id, tmdb_id=tmdb,
                        season_number=item.IndexNumber if value.kind == 'season' else None,
                        episode_start=value.episode_start, episode_end=value.episode_end, confirmed_at=utc_now()))
                self.verify_server(provider, server)
            with self.database.sessions() as session:
                session.execute(delete(MediaBinding).where(MediaBinding.work_id == work_id))
                session.add_all(rows)
                session.commit()
                return [binding_view(x) for x in rows]

    def repair(self, provider, libraries, binding):
        if not binding.tmdb_id:
            return None
        kind = 'Movie' if binding.kind == 'movie' else 'Series'
        matches = [x for x in provider.search(libraries, tmdb=binding.tmdb_id, kinds=kind) if x.tmdb == binding.tmdb_id]
        if binding.kind == 'season':
            matches = [season for series in matches for season in provider.seasons(series.Id)
                       if season.IndexNumber == binding.season_number]
        if len(matches) != 1:
            return None
        # Recheck scope and season's parent TMDB before accepting a repaired ID.
        item, tmdb = self.target(provider, libraries, matches[0].Id, binding.kind)
        return item if tmdb == binding.tmdb_id else None

    def enqueue_sync(self):
        self.require_provider()
        with self.queue_lock:
            with self.database.sessions() as session:
                active = session.scalar(select(Operation).where(Operation.kind == 'emby_sync', Operation.state.in_(['queued', 'running'])))
                if active:
                    return active.id
                operation = Operation(id=str(uuid4()), kind='emby_sync', state='queued', created_at=utc_now())
                session.add(operation)
                session.commit()
                key = operation.id
            self.executor.submit(self.sync, key)
            return key

    def sync(self, key):
        with self.lock:
            error = None
            results = []
            rows = []
            try:
                with self.database.sessions() as session:
                    session.get(Operation, key).state = 'running'
                    state = session.get(ProviderState, 'emby')
                    state.last_attempt_at = utc_now()
                    rows = list(session.scalars(select(MediaBinding)))
                    session.commit()
                provider, server, libraries = self.context()
                targets, episode_pages = {}, {}
                for binding in rows:
                    if self.stop.is_set():
                        raise EmbyError('SYNC_INTERRUPTED')
                    if binding.emby_server_id != server.Id:
                        results.append((binding.id, None, 'unknown', 'IDENTITY_CHANGED'))
                        continue
                    try:
                        target_key = (binding.emby_item_id, binding.kind)
                        if target_key not in targets:
                            targets[target_key] = self.target(provider, libraries, binding.emby_item_id, binding.kind) if binding.emby_item_id else (None, None)
                        item, tmdb = targets[target_key]
                        if item is None:
                            item = self.repair(provider, libraries, binding)
                        if item is None:
                            results.append((binding.id, None, 'unknown', 'RELINK_REQUIRED'))
                            continue
                        if (item.Type == 'Season' and item.IndexNumber != binding.season_number) or (binding.tmdb_id and item.Id == binding.emby_item_id and tmdb != binding.tmdb_id):
                            raise EmbyError('RELINK_REQUIRED', '媒体身份改变，请重新关联。')
                        episodes = []
                        if binding.kind == 'season':
                            if item.Id not in episode_pages:
                                episode_pages[item.Id] = provider.episodes(item.Id)
                            episodes = episode_pages[item.Id]
                        state = observe(item, episodes, binding.episode_start, binding.episode_end)
                        results.append((binding.id, item.Id, state, 'INCOMPLETE_METADATA' if state == 'unknown' else None))
                    except ApiError as failure:
                        if failure.code in {'PROVIDER_AUTH_FAILED', 'RATE_LIMITED', 'IDENTITY_CHANGED'}:
                            raise
                        results.append((binding.id, None, 'unknown', failure.code))
                        error = failure
                self.verify_server(provider, server)
            except ApiError as failure:
                error = failure
                # Incomplete global context invalidates the whole attempted scan.
                results = [(x.id, None, 'unknown', failure.code) for x in rows]
            except Exception:
                logging.getLogger(__name__).error('emby scan failed')
                error = EmbyError()
                results = [(x.id, None, 'unknown', error.code) for x in rows]
            with self.database.sessions() as session:
                now = utc_now()
                for binding_id, item_id, state, reason in results:
                    binding = session.get(MediaBinding, binding_id)
                    if not binding:
                        continue
                    observation = session.get(MediaObservation, binding_id)
                    if observation is None:
                        observation = MediaObservation(binding_id=binding_id)
                        session.add(observation)
                    observation.state, observation.reason = state, reason
                    observation.attempted_at, observation.config_fingerprint = now, self.fingerprint
                    if state in {'present', 'absent'}:
                        observation.checked_at, observation.last_known_state = now, state
                    if item_id:
                        binding.emby_item_id = item_id
                provider_state = session.get(ProviderState, 'emby')
                provider_state.error_code = error.code if error else None
                provider_state.config_fingerprint = self.fingerprint
                if not error:
                    provider_state.last_success_at = now
                operation = session.get(Operation, key)
                operation.state, operation.finished_at = ('failed' if error else 'succeeded'), now
                operation.error_code = error.code if error else None
                operation.error_message = error.message if error else None
                session.commit()

    def start(self):
        if not self.settings.auto_sync or not self.settings.emby_token or not self.database.is_ready():
            return
        def run():
            while not self.stop.is_set():
                try:
                    with self.database.sessions() as session:
                        state = session.get(ProviderState, 'emby')
                        blocked = state.error_code == 'PROVIDER_AUTH_FAILED' and state.config_fingerprint == self.fingerprint
                    if not blocked:
                        self.enqueue_sync()
                except Exception:
                    logging.getLogger(__name__).error('emby background cycle failed')
                self.stop.wait(self.settings.sync_interval_seconds)
        self.worker = threading.Thread(target=run, name='anitrace-emby-scheduler', daemon=True)
        self.worker.start()

    def close(self):
        self.stop.set()
        if self.provider and hasattr(self.provider, 'stop'):
            self.provider.stop.set()
        if self.worker:
            self.worker.join()
        self.executor.shutdown(wait=True)
        if self.provider:
            self.provider.close()
