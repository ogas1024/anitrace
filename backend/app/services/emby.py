"""Confirmed local relations and read-only observations, serialized per instance."""
from concurrent.futures import ThreadPoolExecutor
import logging
import threading
import time
from uuid import uuid4

from sqlalchemy import delete, func, select, text

from app.api.errors import ApiError
from app.api.schemas import CandidatePage, MediaCandidate
from app.db.models import AssociationJob, CollectionSnapshot, MediaBinding, MediaObservation, Operation, ProviderState, Work
from app.providers.emby import Emby, EmbyError
from app.services.media_state import binding_view, fingerprint
from app.services.resources import require_work, utc_now
from app.providers.tmdb import work_target
from app.services.media_matching import episode_range, normalized_name, ranges_overlap, same_day, search_names

logger = logging.getLogger('uvicorn.error.anitrace.emby')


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
    def __init__(self, database, settings, provider=None, *, collections=None):
        self.database, self.settings, self.provider = database, settings, provider
        self.collections = collections
        self.fingerprint = fingerprint(settings)
        self.lock = threading.RLock()
        self.queue_lock = threading.Lock()
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='anitrace-emby')
        self.stop = threading.Event()
        # Bounded, short-lived proposals, never restored/replayed on restart.
        self.link_previews = {}
        from app.services.media_linking import LibraryLinker
        self.linking = LibraryLinker(self)

    def automatic_target(self, work, candidates, provider, libraries, deadline, *, inventory=None):
        target = work_target(work)
        if target and target.startswith('movie/') and inventory is not None:
            matches = [row for row in candidates.values() if row['kind'] == 'movie'
                       and (item := inventory.rows.get(row['item_id'])) and item.actual is True
                       and f'movie/{item.tmdb}' == target]
            if len(matches) == 1:
                return dict(item_id=matches[0]['item_id'], episode_start=None, episode_end=None)
            return None
        if not candidates or not self.collections or not self.settings.bangumi_token:
            return None
        # Shared Bangumi coordinator and request budget; only official public GETs.
        if not self.collections.lock.acquire(timeout=max(0, min(5, deadline - time.monotonic()))):
            raise ApiError(409, 'BUSY', 'Bangumi 正在同步，本批保留待确认。')
        try:
            with self.collections.watching.budget(min(15, max(0, deadline - time.monotonic())), 24):
                bangumi = self.collections.require_provider()
                subject = bangumi.subject(work.bangumi_subject_id)
                chapters = None
                matches = []
                for proposed in candidates.values():
                    if time.monotonic() >= deadline:
                        raise EmbyError('BUDGET_EXCEEDED')
                    if not proposed['tmdb_id']:
                        continue
                    if inventory is None:
                        item, tmdb = self.target(provider, libraries, proposed['item_id'], proposed['kind'])
                    else:
                        item = inventory.rows.get(proposed['item_id'])
                        identity = inventory.rows.get(item.SeriesId) if item and item.Type == 'Season' else item
                        tmdb = identity.tmdb if identity else None
                    if item is None or tmdb != proposed['tmdb_id']:
                        continue
                    # Recheck names against current Bangumi metadata, not stale local search labels.
                    accepted_names = {normalized_name(n) for n in (
                        (subject.name, subject.name_cn) if item.Type == 'Movie' else search_names(subject)) if n}
                    identity = item if item.Type == 'Movie' else (inventory.rows.get(item.SeriesId) if inventory else provider.item(item.SeriesId, libraries))
                    if target:
                        parts = target.split('/')
                        if not identity or identity.tmdb != parts[1] or parts[0] != 'tv' or item.Type != 'Season':
                            continue
                        if len(parts) == 4 and item.IndexNumber != int(parts[3]):
                            continue
                    elif not identity or not any(normalized_name(n) in accepted_names for n in (identity.Name, identity.OriginalTitle) if n):
                        continue
                    if item.Type == 'Movie':
                        if item.actual is not True or subject.platform != '剧场版' or not same_day(subject.date, item.PremiereDate):
                            continue
                        bounds = (None, None)
                    else:
                        if subject.platform not in {'TV', 'WEB'} or not item.IndexNumber or item.IndexNumber != proposed['season_number']:
                            continue
                        if chapters is None:
                            if inventory is not None and subject.id in inventory.chapter_rows:
                                chapters = inventory.chapter_rows[subject.id]
                            else:
                                chapters = bangumi.episodes(subject.id, collected=False, include_dates=True)
                                if inventory is not None:
                                    inventory.chapter_rows[subject.id] = chapters
                        exact_name = any(normalized_name(n) == normalized_name(title)
                            for n in (identity.Name, identity.OriginalTitle) if n
                            for title in (subject.name, subject.name_cn) if title)
                        regular = [c for c in chapters if c['episode_type'] == 0]
                        allow_single = exact_name and len(regular) == 1 and same_day(subject.date, regular[0].get('air_date'))
                        bounds = episode_range(chapters, (inventory or provider).episodes(item.Id),
                            item.IndexNumber, allow_single=allow_single)
                        if bounds is None:
                            continue
                    matches.append(dict(item_id=item.Id, episode_start=bounds[0], episode_end=bounds[1]))
                return matches[0] if len(matches) == 1 else None
        finally:
            self.collections.lock.release()

    def finish_preview(self, key, server, items, works):
        # Distinct Bangumi entries must not automatically claim the same movie/range.
        with self.database.sessions() as session:
            preview_age = (session.get(AssociationJob, 'emby').interval_days * 24 + 1) * 3600
            existing = list(session.scalars(select(MediaBinding).where(MediaBinding.emby_server_id == server.Id)))
        automatic_rows = [x for x in items if x.get('automatic')]
        for row in automatic_rows:
            target = row['automatic']
            conflicts = any(b.emby_item_id == target['item_id'] and ranges_overlap(
                b.episode_start, b.episode_end, target['episode_start'], target['episode_end']) for b in existing)
            conflicts |= any(other is not row and other['automatic']['item_id'] == target['item_id'] and ranges_overlap(
                other['automatic']['episode_start'], other['automatic']['episode_end'], target['episode_start'], target['episode_end']) for other in automatic_rows)
            row['range_conflict'] = conflicts
        for row in automatic_rows:
            if row['range_conflict']:
                row['automatic'], row['error_code'] = None, 'RANGE_CONFLICT'
        now = time.monotonic()
        self.link_previews = {key: value for key, value in self.link_previews.items() if value['expires'] > now}
        if len(self.link_previews) >= 8:
            self.link_previews.pop(next(iter(self.link_previews)))
        automatic_bindings = []
        for row in items:
            if row.get('automatic'):
                target = row['automatic']
                proposed = next(c for c in row['candidates'] if c['item_id'] == target['item_id'])
                automatic_bindings.append(MediaBinding(id=str(uuid4()), work_id=row['work_id'], kind=proposed['kind'],
                    emby_server_id=server.Id, emby_item_id=target['item_id'], tmdb_id=proposed['tmdb_id'],
                    season_number=proposed['season_number'], episode_start=target['episode_start'],
                    episode_end=target['episode_end'], confirmed_at=utc_now()))
                row['linked'] = True
                row['linked_label'] = proposed['name'] + (f" · 第 {target['episode_start']}–{target['episode_end']} 集" if target['episode_start'] is not None else ' · 电影')
        self.commit_links(automatic_bindings, matched_works=works)
        self.link_previews[key] = dict(server=server.Id, fingerprint=self.fingerprint, expires=now + preview_age,
            items=items, applied=None, choices=None)
        logger.info('emby auto_link_finish preview_id=%s works=%d linked=%d candidates=%d errors=%d', key, len(items),
            len(automatic_bindings), sum(len(x['candidates']) for x in items), sum(bool(x['error_code']) for x in items))
        return dict(preview_id=key, items=items, next_after=None,
            remaining=0, linked=len(automatic_bindings))

    def apply_links(self, key, choices):
        with self.lock, self.require_provider().budget(seconds=300, attempts=4000):
            preview = self.link_previews.get(key)
            if not preview or preview['expires'] <= time.monotonic() or preview['fingerprint'] != self.fingerprint:
                raise ApiError(409, 'PREVIEW_EXPIRED', '关联建议已过期或服务已重启，请重新查找。')
            chosen = sorted((x.work_id, x.item_id) for x in choices)
            if preview['applied'] is not None:
                if preview['choices'] != chosen:
                    raise ApiError(409, 'PREVIEW_USED', '关联建议已保存，请重新扫描。')
                return preview['applied']
            provider, server, libraries = self.context()
            if server.Id != preview['server']:
                raise ApiError(409, 'IDENTITY_CHANGED', 'Emby 服务器改变，请重新查找关联。')
            proposals = {x['work_id']: {c['item_id']: c for c in x['candidates']} for x in preview['items']}
            rows = []
            deadline = time.monotonic() + 300
            for work_id, item_id in chosen:
                proposed = proposals.get(work_id, {}).get(item_id)
                if not proposed:
                    raise ApiError(422, 'TARGET_INVALID', '请选择本批建议中的具体电影或季。')
                if time.monotonic() >= deadline:
                    raise ApiError(503, 'BUDGET_EXCEEDED', '核对超时，尚未保存本批关联，请重试。')
                item, tmdb = self.target(provider, libraries, item_id, proposed['kind'])
                if (item is None or tmdb != proposed['tmdb_id'] or
                        (item.Type == 'Season' and (item.IndexNumber != proposed['season_number'] or item.SeriesId != proposed['series_item_id']))):
                    raise ApiError(409, 'PREVIEW_STALE', '候选媒体身份改变，请重新查找。')
                rows.append(MediaBinding(id=str(uuid4()), work_id=work_id, kind=proposed['kind'],
                    emby_server_id=server.Id, emby_item_id=item.Id, tmdb_id=tmdb,
                    season_number=item.IndexNumber if item.Type == 'Season' else None, confirmed_at=utc_now()))
            self.verify_server(provider, server)
            self.commit_links(rows)
            preview['choices'], preview['applied'] = chosen, dict(linked=len(rows))
            logger.info('emby link_apply preview_id=%s linked=%d', key, len(rows))
            return preview['applied']

    def commit_links(self, rows, *, matched_works=None):
        if not rows:
            return
        with self.database.sessions() as session:
            session.execute(text('BEGIN IMMEDIATE'))
            for row in rows:
                snapshot = session.get(CollectionSnapshot, row.work_id)
                if not snapshot or not snapshot.present or session.scalar(select(MediaBinding.id).where(MediaBinding.work_id == row.work_id)):
                    raise ApiError(409, 'PREVIEW_STALE', '作品收藏或关联已改变，已有关系已保留，请重新查找。')
                if matched_works is not None:
                    original = matched_works[row.work_id]
                    work = session.get(Work, row.work_id)
                    if (work_target(work), work.name, work.name_cn, work.air_date) != (
                            work_target(original), original.name, original.name_cn, original.air_date):
                        raise ApiError(409, 'PREVIEW_STALE', '作品资料或 TMDB 链接已经变化，请重新核对。')
                    others = session.scalars(select(MediaBinding).where(MediaBinding.emby_server_id == row.emby_server_id,
                        MediaBinding.emby_item_id == row.emby_item_id))
                    if any(ranges_overlap(b.episode_start, b.episode_end, row.episode_start, row.episode_end) for b in others):
                        raise ApiError(409, 'PREVIEW_STALE', '目标范围已有其他作品关联，请人工核对。')
            session.add_all(rows)
            if matched_works is not None:
                session.flush()
                # Automatic links have just proved actual media in this exact
                # range. Publish that observation atomically with the binding.
                now = utc_now()
                session.add_all(MediaObservation(binding_id=row.id, state='present', last_known_state='present',
                    checked_at=now, attempted_at=now, reason=None, config_fingerprint=self.fingerprint) for row in rows)
                state = session.get(ProviderState, 'emby')
                if state.identity != rows[0].emby_server_id:
                    raise ApiError(409, 'PREVIEW_STALE', '媒体服务器已改变，已有资料保留。')
                state.config_fingerprint, state.error_code = self.fingerprint, None
            session.commit()

    def require_provider(self):
        if not self.settings.emby_token or not self.settings.emby_base_url:
            raise ApiError(503, 'NOT_CONFIGURED', '尚未配置 Emby 连接。')
        if self.provider is None:
            self.provider = Emby(self.settings.emby_base_url, self.settings.emby_token, self.settings.emby_library_ids)
        return self.provider

    def context(self):
        provider = self.require_provider()
        server = provider.server()
        if self.settings.emby_server_id and self.settings.emby_server_id != server.Id:
            raise EmbyError("IDENTITY_CHANGED", "Emby 服务器与已保存的连接身份不一致。", 409)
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
                active = next((row for row in session.scalars(select(Operation).where(Operation.kind == 'emby_sync', Operation.state.in_(['queued', 'running']))) if not row.result_body or row.result_body.get('type') != 'media_link'), None)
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
            started = time.monotonic()
            logger.info('emby sync_start operation_id=%s', key)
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
                logger.info('emby sync_targets operation_id=%s targets=%d', key, len(rows))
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
                        logger.warning('emby sync_target_failed operation_id=%s binding_id=%s code=%s', key, binding.id, failure.code)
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
                summary = dict(checked_targets=len(results), present_targets=sum(x[2] == 'present' for x in results),
                    absent_targets=sum(x[2] == 'absent' for x in results), unknown_targets=sum(x[2] == 'unknown' for x in results),
                    unlinked_works=session.scalar(select(func.count()).select_from(CollectionSnapshot).where(
                        CollectionSnapshot.present.is_(True), ~select(MediaBinding.id).where(MediaBinding.work_id == CollectionSnapshot.work_id).exists())))
                operation.result_body = {'media_summary': summary}
                session.commit()
            logger.info('emby sync_finish operation_id=%s state=%s code=%s elapsed_ms=%d summary=%s',
                key, 'failed' if error else 'succeeded', error.code if error else 'OK', int((time.monotonic() - started) * 1000), summary)

    def close(self):
        self.stop.set()
        if self.provider and hasattr(self.provider, 'stop'):
            self.provider.stop.set()
        self.executor.shutdown(wait=True)
        if self.provider:
            self.provider.close()
