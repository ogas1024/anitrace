"""Emby-first inventory matching, executed once in the instance's media worker."""
from collections import defaultdict
import copy
import logging
import time
from uuid import uuid4

from sqlalchemy import select

from app.api.errors import ApiError
from app.db.models import CollectionSnapshot, MediaBinding, Operation, Work
from app.providers.emby import EmbyError
from app.providers.tmdb import work_target
from app.services.media_matching import normalized_name, search_names
from app.services.resources import utc_now

logger = logging.getLogger('uvicorn.error.anitrace.emby')


class InventoryView:
    """Job-scoped, scope-validated inventory and shared episode reads."""
    def __init__(self, provider, inventory):
        self.provider = provider
        self.rows = {row.Id: row for row in inventory}
        self.season_rows = {}
        self.episode_rows = {}
        self.chapter_rows = {}

    def seasons(self, series_id):
        if series_id not in self.season_rows:
            rows = self.provider.seasons(series_id)
            self.season_rows[series_id] = rows
            self.rows.update((row.Id, row) for row in rows)
        return self.season_rows[series_id]

    def episodes(self, season_id):
        if season_id not in self.episode_rows:
            self.episode_rows[season_id] = self.provider.episodes(season_id)
        return self.episode_rows[season_id]


class WorkIndex:
    def __init__(self, works):
        self.names = defaultdict(set)
        self.identities = defaultdict(set)
        for work in works:
            target = work_target(work)
            if target:
                kind, tmdb, *_ = target.split('/')
                self.identities[kind, tmdb].add(work.id)
            else:
                for name in search_names(work):
                    self.names[normalized_name(name)].add(work.id)

    def matches(self, item):
        kind = 'movie' if item.Type == 'Movie' else 'tv'
        works = self.identities[kind, item.tmdb].copy()
        for name in (item.Name, item.OriginalTitle):
            if name:
                works.update(self.names[normalized_name(name)])
        return works


class LibraryLinker:
    def __init__(self, media):
        self.media = media

    @staticmethod
    def query():
        # Inventory matching is a phase of Emby synchronization. Reuse the
        # existing durable operation record, distinctly marked from refresh.
        return select(Operation).where(Operation.kind == 'emby_sync',
            Operation.result_body['type'].as_string() == 'media_link')

    def job(self, key=None):
        with self.media.database.sessions() as session:
            query = self.query().where(Operation.id == key) if key else self.query().order_by(Operation.created_at.desc()).limit(1)
            operation = session.scalar(query)
            if operation is None:
                if key:
                    raise ApiError(404, 'NOT_FOUND', '未找到媒体关联任务。')
                return None
            value = copy.deepcopy(operation.result_body)
            value.update(id=operation.id, state=operation.state,
                error=None if not operation.error_code else dict(code=operation.error_code, message=operation.error_message))
            preview = self.media.link_previews.get(operation.id)
            value['can_apply'] = bool(preview and preview['expires'] > time.monotonic() and preview['fingerprint'] == self.media.fingerprint)
            if value.get('preview'):
                bindings = {row.work_id for row in session.scalars(select(MediaBinding))}
                for row in value['preview']['items']:
                    if not row['linked'] and row['work_id'] in bindings:
                        row['linked'], row['linked_label'] = True, '已保存的媒体关联'
            return value

    def enqueue(self):
        self.media.require_provider()
        with self.media.queue_lock:
            with self.media.database.sessions.begin() as session:
                active = session.scalar(self.query().where(Operation.state.in_(['queued', 'running'])))
                if active:
                    key = active.id
                else:
                    key = str(uuid4())
                    session.add(Operation(id=key, kind='emby_sync', state='queued', created_at=utc_now(),
                        result_body=dict(type='media_link', phase='inventory', media_total=None, media_scanned=0,
                            works_total=0, works_checked=0, preview=None)))
            if not active:
                self.media.executor.submit(self.run, key)
        return self.job(key)

    def progress(self, key, **values):
        with self.media.database.sessions.begin() as session:
            operation = session.get(Operation, key)
            operation.result_body = dict(operation.result_body, **values)

    def check(self, deadline):
        if self.media.stop.is_set():
            raise EmbyError('SYNC_INTERRUPTED', '关联任务已中断，已有资料保留。')
        if time.monotonic() >= deadline:
            raise EmbyError('BUDGET_EXCEEDED', '媒体关联读取超时，已有资料保留，请稍后重试。')

    def run(self, key):
        from app.services.emby import candidate
        started = time.monotonic()
        deadline = started + 900
        error = None
        logger.info('emby auto_link_start operation_id=%s', key)
        with self.media.database.sessions.begin() as session:
            session.get(Operation, key).state = 'running'
        try:
            provider = self.media.require_provider()
            with provider.budget():
                provider, server, libraries = self.media.context()
                inventory = provider.inventory(libraries)
                self.media.verify_server(provider, server)
            self.progress(key, media_total=len(inventory), phase='matching')
            with self.media.database.sessions() as session:
                works = list(session.scalars(select(Work).join(CollectionSnapshot).where(
                    CollectionSnapshot.present.is_(True),
                    ~select(MediaBinding.id).where(MediaBinding.work_id == Work.id).exists()).order_by(Work.id)))
            by_id = {work.id: work for work in works}
            index_by_work = WorkIndex(works)
            view = InventoryView(provider, inventory)
            candidates, failures, parents = defaultdict(dict), {}, defaultdict(set)
            # Drive all remote work from existing Emby items. No title
            # searches and no reads for collections absent from this list.
            for index, item in enumerate(inventory):
                self.check(deadline)
                matched = index_by_work.matches(item)
                if matched:
                    for work_id in matched:
                        parents[work_id].add(item.Id)
                    try:
                        with provider.budget():
                            targets = [item] if item.Type == 'Movie' else view.seasons(item.Id)
                            if len(targets) > 50:
                                raise EmbyError('TOO_MANY_CANDIDATES')
                            for target in targets:
                                if target.Type == 'Season' and target.IndexNumber is None:
                                    continue
                                proposed = candidate(target, item if target.Type == 'Season' else None)
                                if target.Type == 'Season':
                                    proposed.name = f'{item.Name} · {target.Name}'
                                proposed.match_reason = '媒体库中的具体电影／季；请核对年份与 Bangumi 分部范围'
                                for work_id in matched:
                                    candidates[work_id][target.Id] = proposed.model_dump()
                    except ApiError as failure:
                        if failure.code in {'PROVIDER_AUTH_FAILED', 'RATE_LIMITED', 'IDENTITY_CHANGED'}:
                            raise
                        failures.update((work_id, failure.code) for work_id in matched)
                if (index + 1) % 10 == 0 or index + 1 == len(inventory):
                    self.progress(key, media_scanned=index + 1)
            selected = sorted(set(candidates) | set(failures))
            self.progress(key, works_total=len(selected), phase='verifying')
            items = []
            for index, work_id in enumerate(selected):
                self.check(deadline)
                work = by_id[work_id]
                proposed = candidates[work_id]
                failure_code, automatic = failures.get(work_id), None
                if len(proposed) > 50:
                    failure_code = 'TOO_MANY_CANDIDATES'
                if not failure_code:
                    try:
                        with provider.budget():
                            automatic = self.media.automatic_target(work, proposed, provider, libraries,
                                min(deadline, time.monotonic() + 45), inventory=view)
                    except ApiError as failure:
                        if failure.code in {'PROVIDER_AUTH_FAILED', 'RATE_LIMITED', 'IDENTITY_CHANGED'}:
                            raise
                        failure_code = failure.code
                items.append(dict(work_id=work.id, title=work.name_cn or work.name, air_date=work.air_date,
                    candidates=[] if failure_code else list(proposed.values()), error_code=failure_code,
                    automatic=automatic, linked=False, linked_label=None))
                self.progress(key, works_checked=index + 1)
            self.check(deadline)
            # A small bulk scope recheck replaces repeated logical-library
            # ancestor/name searches for every proposed relationship.
            self.progress(key, phase='confirming')
            current = InventoryView(provider, [])
            current_parents = defaultdict(set)
            if any(row['automatic'] for row in items):
                with provider.budget():
                    current = InventoryView(provider, provider.inventory(libraries))
                current.chapter_rows = view.chapter_rows
                for item in current.rows.values():
                    for work_id in index_by_work.matches(item):
                        current_parents[work_id].add(item.Id)
            for row in items:
                if not row['automatic']:
                    continue
                self.check(deadline)
                chosen = row['automatic']
                proposed = candidates[row['work_id']][chosen['item_id']]
                try:
                    with provider.budget():
                        if current_parents[row['work_id']] != parents[row['work_id']]:
                            raise ApiError(409, 'PREVIEW_STALE', '媒体候选已变化，请重新扫描。')
                        fresh = {}
                        for parent_id in current_parents[row['work_id']]:
                            parent = current.rows[parent_id]
                            if parent.Type == 'Movie':
                                fresh[parent.Id] = candidate(parent).model_dump()
                            else:
                                for season in current.seasons(parent.Id):
                                    if season.IndexNumber is not None:
                                        fresh[season.Id] = candidate(season, parent).model_dump()
                        verified = self.media.automatic_target(by_id[row['work_id']], fresh,
                            provider, libraries, min(deadline, time.monotonic() + 45), inventory=current)
                    fresh_target = fresh.get(chosen['item_id'])
                    identity_fields = ('kind', 'tmdb_id', 'series_item_id', 'season_number')
                    if verified != chosen or not fresh_target or any(fresh_target[k] != proposed[k] for k in identity_fields):
                        row['automatic'], row['error_code'] = None, 'PREVIEW_STALE'
                except ApiError as failure:
                    if failure.code in {'PROVIDER_AUTH_FAILED', 'RATE_LIMITED', 'IDENTITY_CHANGED'}:
                        raise
                    row['automatic'], row['error_code'] = None, failure.code
            with provider.budget():
                if provider.libraries() != libraries:
                    raise EmbyError('LIBRARY_UNAVAILABLE')
                self.media.verify_server(provider, server)
            with self.media.lock:
                preview = self.media.finish_preview(key, server, items, by_id)
            self.progress(key, phase='done', preview=preview)
        except ApiError as failure:
            error = failure
        except Exception as failure:
            logger.error('emby auto_link_error operation_id=%s error_type=%s', key, type(failure).__name__)
            error = ApiError(500, 'LINK_FAILED', '媒体关联任务未完成，已保存的关联保留。')
        with self.media.database.sessions.begin() as session:
            operation = session.get(Operation, key)
            operation.state = 'failed' if error else 'succeeded'
            operation.finished_at = utc_now()
            operation.error_code = error.code if error else None
            operation.error_message = error.message if error else None
        logger.info('emby auto_link_finish operation_id=%s state=%s code=%s elapsed_ms=%d',
            key, 'failed' if error else 'succeeded', error.code if error else 'OK', int((time.monotonic() - started) * 1000))
