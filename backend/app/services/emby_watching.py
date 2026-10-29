"""Opt-in evidence collector. No raw events, guessed mappings or replayed writes."""
from datetime import datetime, timedelta, timezone
import threading
import time
from uuid import uuid4

from sqlalchemy import func, select, text

from app.api.errors import ApiError
from app.api import emby_watch_schemas as dto
from app.api.history_schemas import UNKNOWN, EpisodeInput
from app.db.models import (EmbyWatchEvidence as Evidence, EmbyWatchMapping as Mapping,
    EmbyWatchPreference as Preference, EmbyWatchPreview as Preview, MediaBinding,
    ProviderState, ResumePoint, WatchEpisode, WatchRecord, WatchRun, Work)
from app.db.models import EmbyWatchRequest, HistoryMutation, HistoryImportRequest, Operation
from app.services.history import new_record, owned_episode, require, revision, set_time
from app.services.history_imports import digest
from app.services.resources import utc_now

TICKS = 10_000_000
MAX_MAPPINGS = 500


def view(row, model):
    return model.model_validate({key: getattr(row, key) for key in model.model_fields if hasattr(row, key)}).model_dump(mode='json')


def binding_signature(rows):
    return digest(sorted([(r.emby_server_id, r.emby_item_id, r.kind, r.tmdb_id,
        r.season_number, r.episode_start, r.episode_end) for r in rows], key=str))


def bindings(session, work_id):
    return list(session.scalars(select(MediaBinding).where(MediaBinding.work_id == work_id)))


def applicable_run(session, work_id, occurred_at):
    """Only a dated, unambiguous interval can capture a late event."""
    if occurred_at is None:
        return None, False
    when = datetime.fromisoformat(occurred_at).timestamp()
    rows = list(session.scalars(select(WatchRun).where(WatchRun.work_id == work_id, WatchRun.state != 'draft')))
    candidates = []
    ambiguous = False
    for row in rows:
        if row.start_time['precision'] != 'exact':
            ambiguous = True
            continue
        start = datetime.fromisoformat(row.start_time['value']).timestamp()
        if row.end_time['precision'] == 'exact':
            end = datetime.fromisoformat(row.end_time['value']).timestamp()
        elif row.state in {'active', 'paused'}:
            end = float('inf')
        else:
            ambiguous = True
            continue
        if start <= when <= end:
            candidates.append(row.id)
    return (candidates[0], False) if len(candidates) == 1 and not ambiguous else (None, bool(candidates) or ambiguous)


def coverage(rows, stop):
    """Conservative sample coverage, policy v1. No inference from Played/PlayCount."""
    if not stop.session_id or not stop.occurred_at or not stop.runtime_ticks:
        return False
    runtime = stop.runtime_ticks / TICKS
    if runtime < 300 or not stop.position_ticks or stop.position_ticks < stop.runtime_ticks - 30 * TICKS:
        return False
    points = sorted([r for r in rows if r.occurred_at and r.position_ticks is not None], key=lambda r: datetime.fromisoformat(r.occurred_at))
    if len(points) > 4000 or len(points) < 3 or points[0].event != 'playback.start':
        return False
    intervals = []
    for left, right in zip(points, points[1:]):
        elapsed = (datetime.fromisoformat(right.occurred_at) - datetime.fromisoformat(left.occurred_at)).total_seconds()
        advance = (right.position_ticks - left.position_ticks) / TICKS
        # Long gaps, pause, seeks, duplicate clocks and accelerated reports do not prove coverage.
        if not left.paused and 0 < elapsed <= 90 and 0 < advance <= elapsed * 1.25 + 2:
            intervals.append((left.position_ticks / TICKS, min(runtime, right.position_ticks / TICKS)))
    merged = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    covered = sum(end - start for start, end in merged)
    # Absolute, bounded OP/ED allowance; deliberately no universal completion percentage.
    return bool(merged and merged[0][0] <= 120 and merged[-1][1] >= runtime - 30
        and runtime - covered <= min(180, runtime / 5))


class EmbyWatching:
    def __init__(self, database, settings, media, collections):
        self.database, self.settings, self.media, self.collections = database, settings, media, collections
        self.lock = threading.RLock()

    @property
    def configured(self):
        return bool(self.settings.emby_token and self.settings.emby_base_url
            and self.settings.emby_watch_server_id and self.settings.emby_watch_user_id)

    def context(self):
        if not self.configured:
            raise ApiError(503, 'NOT_CONFIGURED', '尚未配置 Emby 观看服务器与用户。')
        provider, server, libraries = self.media.context()
        if server.Id != self.settings.emby_watch_server_id:
            raise ApiError(409, 'IDENTITY_CHANGED', 'Emby 观看服务器身份改变，请重新核对配置。')
        return provider, server, libraries

    def status(self):
        with self.database.sessions() as session:
            row = session.get(Preference, 1)
            same_context = row is not None and row.context_hash == self.collection_context()
            last = session.scalar(select(func.max(Evidence.received_at)).where(
                Evidence.server_id == self.settings.emby_watch_server_id, Evidence.user_id == self.settings.emby_watch_user_id))
            return dict(configured=self.configured, webhook_configured=bool(self.settings.emby_webhook_secret),
                enabled=row.enabled if same_context else False, auto_record=row.auto_record if same_context else False,
                sync_episodes=row.sync_episodes if same_context else False, revision=row.revision if row else 0, last_received_at=last,
                mapped_media=session.scalar(select(func.count()).select_from(Mapping).where(Mapping.active.is_(True),
                    Mapping.server_id == self.settings.emby_watch_server_id, Mapping.user_id == self.settings.emby_watch_user_id)))

    def collection_context(self):
        return digest([self.settings.emby_watch_server_id, self.settings.emby_watch_user_id, self.media.fingerprint])

    def preferences(self, value):
        if value.enabled and not self.configured:
            raise ApiError(503, 'NOT_CONFIGURED', '请先配置 Emby 观看身份。')
        with self.database.sessions() as session:
            session.execute(text('BEGIN IMMEDIATE'))
            row = session.get(Preference, 1)
            revision(row, value.expected_revision)
            if row is None:
                row = Preference(id=1, revision=0)
                session.add(row)
            row.enabled, row.auto_record, row.sync_episodes = value.enabled, value.auto_record, value.sync_episodes
            row.context_hash = self.collection_context()
            row.revision += 1
            session.commit()
        return self.status()

    def media_items(self, work_id):
        """Read each confirmed target once. Never infer an episode mapping."""
        with self.database.sessions() as session:
            require(session, Work, work_id)
            targets = bindings(session, work_id)
        provider, server, libraries = self.context()
        items = {}
        for target in targets:
            if target.emby_server_id != server.Id or not target.emby_item_id:
                raise ApiError(409, 'RELINK_REQUIRED', '媒体关联已失效，请重新关联。')
            item, tmdb = self.media.target(provider, libraries, target.emby_item_id, target.kind)
            if not item or tmdb != target.tmdb_id or (target.kind == 'season' and item.IndexNumber != target.season_number):
                raise ApiError(409, 'RELINK_REQUIRED', '媒体关联身份已改变，请重新关联。')
            rows = [item] if target.kind == 'movie' else provider.episodes(item.Id)
            for row in rows:
                if row.Type == 'Episode' and target.episode_start is not None:
                    first, last = row.IndexNumber, row.IndexNumberEnd if row.IndexNumberEnd is not None else row.IndexNumber
                    if first is None or last is None or first < target.episode_start or last > target.episode_end:
                        continue
                if row.actual is True:
                    items[row.Id] = dict(item_id=row.Id, name=row.Name[:1000], kind='movie' if row.Type == 'Movie' else 'episode',
                        index=row.IndexNumber, index_end=row.IndexNumberEnd)
        self.media.verify_server(provider, server)
        return list(items.values()), binding_signature(targets)

    def list_mappings(self, work_id):
        with self.database.sessions() as session:
            require(session, Work, work_id)
            return [view(r, dto.Mapping) for r in session.scalars(select(Mapping).where(Mapping.work_id == work_id,
                Mapping.server_id == self.settings.emby_watch_server_id, Mapping.user_id == self.settings.emby_watch_user_id))]

    def save_mapping(self, work_id, value):
        if not value.active:
            with self.lock, self.database.sessions() as session:
                session.execute(text('BEGIN IMMEDIATE'))
                row = session.scalar(select(Mapping).where(Mapping.work_id == work_id,
                    Mapping.server_id == self.settings.emby_watch_server_id, Mapping.user_id == self.settings.emby_watch_user_id,
                    Mapping.item_id == value.item_id))
                if row is None:
                    raise ApiError(404, 'NOT_FOUND', '未找到对应关系。')
                revision(row, value.expected_revision)
                row.active, row.revision = False, row.revision + 1
                session.commit()
                return view(row, dto.Mapping)
        # Same lock as media replacement; recheck local binding signature before commit.
        with self.lock, self.media.lock:
            items, signature = self.media_items(work_id)
            item = next((r for r in items if r['item_id'] == value.item_id), None)
            if item is None or (item['kind'] == 'movie') != (not value.episode_ids):
                raise ApiError(422, 'MAPPING_INVALID', '电影对应整部，单集或合并文件须明确选择全部章节。')
            provider, server, _ = self.context()
            visible = provider.user_item(self.settings.emby_watch_user_id, value.item_id)
            if visible.Type != ('Movie' if item['kind'] == 'movie' else 'Episode'):
                raise ApiError(422, 'TARGET_UNREADABLE', '指定用户无法确认此媒体。')
            self.media.verify_server(provider, server)
            # Identity verification uses H01's documented bounded Bangumi endpoint, outside the transaction.
            from app.services.history import prepare_episode
            for episode_id in value.episode_ids:
                prepare_episode(self.database, self.collections, work_id, episode_id)
            with self.database.sessions() as session:
                session.execute(text('BEGIN IMMEDIATE'))
                if binding_signature(bindings(session, work_id)) != signature:
                    raise ApiError(409, 'REVISION_CONFLICT', '媒体关联已改变，请重新读取。')
                for ep in value.episode_ids:
                    owned_episode(session, work_id, ep)
                row = session.scalar(select(Mapping).where(Mapping.server_id == self.settings.emby_watch_server_id,
                    Mapping.user_id == self.settings.emby_watch_user_id, Mapping.item_id == value.item_id, Mapping.work_id == work_id))
                conflict = session.scalar(select(Mapping.id).where(Mapping.server_id == self.settings.emby_watch_server_id,
                    Mapping.user_id == self.settings.emby_watch_user_id, Mapping.item_id == value.item_id,
                    Mapping.work_id != work_id, Mapping.active.is_(True)))
                if conflict:
                    raise ApiError(409, 'MAPPING_CONFLICT', '此媒体已明确对应另一作品，请先解除原映射。')
                revision(row, value.expected_revision)
                if row is None:
                    if session.scalar(select(func.count()).select_from(Mapping).where(Mapping.active.is_(True))) >= MAX_MAPPINGS:
                        raise ApiError(422, 'LIMIT_EXCEEDED', '最多启用 500 个媒体映射。')
                    row = Mapping(id=str(uuid4()), work_id=work_id, server_id=self.settings.emby_watch_server_id,
                        user_id=self.settings.emby_watch_user_id, item_id=value.item_id, revision=0)
                    session.add(row)
                row.binding_signature, row.item_name, row.episode_ids = signature, item['name'], value.episode_ids
                row.active, row.confirmed_at, row.revision = value.active, utc_now(), row.revision + 1
                session.commit()
                return view(row, dto.Mapping)

    def current_mapping(self, session, item_id):
        row = session.scalar(select(Mapping).where(Mapping.server_id == self.settings.emby_watch_server_id,
            Mapping.user_id == self.settings.emby_watch_user_id, Mapping.item_id == item_id, Mapping.active.is_(True)))
        if row and row.binding_signature == binding_signature(bindings(session, row.work_id)):
            return row
        return None

    def verify_mapping(self, mapping, *, context=None, parents=None, deadline=None):
        """One user item and at most 20 confirmed parents, never a season scan per event."""
        own_context = context is None
        provider, server, libraries = context or self.context()
        parents = parents if parents is not None else {}
        if deadline is not None and time.monotonic() >= deadline:
            raise ApiError(503, 'COLLECTION_BUDGET_EXCEEDED', '核对超出本次时间预算，请缩小映射范围后重试。')
        with self.database.sessions() as session:
            targets = bindings(session, mapping.work_id)
        if mapping.binding_signature != binding_signature(targets):
            raise ApiError(409, 'MAPPING_CHANGED', '媒体关联已改变。')
        item = provider.user_item(self.settings.emby_watch_user_id, mapping.item_id)
        if item.actual is not True:
            raise ApiError(409, 'TARGET_UNREADABLE', '用户媒体的实际身份不可确认。')
        for target in targets:
            if target.emby_server_id != server.Id or not target.emby_item_id:
                continue
            if target.kind == 'movie' and (item.Type != 'Movie' or item.Id != target.emby_item_id):
                continue
            if target.kind == 'season' and (item.Type != 'Episode' or item.SeasonId != target.emby_item_id):
                continue
            key = target.emby_item_id, target.kind
            if key not in parents:
                if deadline is not None and time.monotonic() >= deadline:
                    raise ApiError(503, 'COLLECTION_BUDGET_EXCEEDED', '核对超出本次时间预算，请稍后重试。')
                parents[key] = self.media.target(provider, libraries, target.emby_item_id, target.kind)
            parent, tmdb = parents[key]
            if not parent or tmdb != target.tmdb_id or (target.kind == 'season' and parent.IndexNumber != target.season_number):
                continue
            if target.episode_start is not None:
                start, end = item.IndexNumber, item.IndexNumberEnd if item.IndexNumberEnd is not None else item.IndexNumber
                if start is None or end is None or start < target.episode_start or end > target.episode_end:
                    continue
            if own_context:
                self.media.verify_server(provider, server)
            return item
        raise ApiError(409, 'TARGET_UNREADABLE', '媒体不在已确认范围内。')

    def receive(self, value):
        if (value.Server.Id, value.User.Id) != (self.settings.emby_watch_server_id, self.settings.emby_watch_user_id):
            raise ApiError(403, 'SOURCE_REJECTED', '事件不在配置的来源范围内。')
        if value.Date and datetime.fromisoformat(value.Date) > datetime.now(timezone.utc) + timedelta(minutes=5):
            raise ApiError(422, 'VALIDATION_ERROR', '事件时间超出允许范围。')
        p = value.PlaybackInfo
        # Time is part of fallback identity: actual rewatches on the same day survive.
        identity = [value.Server.Id, value.User.Id, value.Item.Id, value.Event, value.Date,
            p.PlaySessionId, p.PositionTicks, p.IsPaused]
        if value.Date is None and p.PlaySessionId is None:
            # Indistinguishable weak notifications collapse, never establish repeated viewings.
            identity.append('undated-weak')
        key = digest(identity)
        with self.database.sessions() as session:
            session.execute(text('BEGIN IMMEDIATE'))
            previous = session.scalar(select(Evidence).where(Evidence.dedupe_key == key))
            if previous:
                return previous.id, False
            pref = session.get(Preference, 1)
            if not pref or not pref.enabled or pref.context_hash != self.collection_context():
                raise ApiError(409, 'COLLECTION_DISABLED', 'Emby 观看采集尚未启用。')
            if session.scalar(select(func.count()).select_from(Evidence).where(Evidence.state == 'queued')) >= 1000:
                raise ApiError(503, 'COLLECTOR_BUSY', '采集暂时繁忙，请稍后重试。')
            mapping = self.current_mapping(session, value.Item.Id)
            row = Evidence(id=str(uuid4()), dedupe_key=key, server_id=value.Server.Id, user_id=value.User.Id,
                item_id=value.Item.Id, session_id=p.PlaySessionId, work_id=mapping.work_id if mapping else None,
                mapping_id=mapping.id if mapping else None, mapping_revision=mapping.revision if mapping else None,
                episode_ids=mapping.episode_ids if mapping else [], source='webhook', event=value.Event,
                occurred_at=value.Date, received_at=utc_now(), position_ticks=p.PositionTicks,
                runtime_ticks=value.Item.RunTimeTicks, paused=p.IsPaused or value.Event == 'playback.pause',
                state='queued', reason='received', record_ids=[], revision=1)
            session.add(row)
            session.commit()
            return row.id, True

    def page(self, work_id=None, state='pending', limit=24, offset=0):
        with self.database.sessions() as session:
            query = select(Evidence).where(Evidence.state == state)
            if work_id:
                query = query.where(Evidence.work_id == work_id)
            query = query.order_by(Evidence.received_at.desc(), Evidence.id)
            total = session.scalar(select(func.count()).select_from(query.subquery()))
            rows = session.scalars(query.limit(limit).offset(offset))
            values = []
            for row in rows:
                work = session.get(Work, row.work_id) if row.work_id else None
                mapping = session.get(Mapping, row.mapping_id) if row.mapping_id else None
                title = ' · '.join(filter(None, [work.name_cn or work.name if work else None, mapping.item_name if mapping else None]))
                values.append(view(row, dto.Evidence) | {'title': title})
            return dict(items=values, total=total, limit=limit, offset=offset)

    def create_records(self, session, row, watch_time, *, explicit=False):
        run_id, ambiguous = applicable_run(session, row.work_id, row.occurred_at)
        if ambiguous and not explicit:
            row.state, row.reason = 'pending', 'run_ambiguous'
            return False
        if not row.episode_ids:
            # Emby never ends a user's whole-work run or changes the five-state collection.
            # Existing completion may be this same viewing; ask to link it explicitly.
            existing = session.scalar(select(WatchRecord.id).where(WatchRecord.work_id == row.work_id,
                WatchRecord.run_id == run_id, WatchRecord.kind == 'work_completed', WatchRecord.retracted.is_(False),
                WatchRecord.source['kind'].as_string() != 'emby'))
            if existing and not explicit:
                row.state, row.reason = 'pending', 'possible_duplicate'
                return False
        else:
            existing = session.scalar(select(WatchRecord.id).where(WatchRecord.work_id == row.work_id,
                WatchRecord.run_id == run_id, WatchRecord.episode_id.in_(row.episode_ids), WatchRecord.retracted.is_(False),
                WatchRecord.source['kind'].as_string() != 'emby'))
            if existing and not explicit:
                row.state, row.reason = 'pending', 'possible_duplicate'
                return False
        ids = []
        for episode_id in row.episode_ids or [None]:
            owned_episode(session, row.work_id, episode_id)
            record = new_record(session, row.work_id, 'episode_completed' if episode_id else 'work_completed',
                watch_time, run_id, episode_id)
            record.source = {'kind': 'emby', 'import_id': None}
            if episode_id is None and run_id is not None:
                record.source = record.source | {'work_completion_confirmed': False}
            ids.append(record.id)
        row.record_ids, row.state, row.reason = ids, 'recorded', 'user_confirmed' if explicit else 'coverage_v1'
        return True

    def process(self, evidence_id, *, allow_remote=False):
        with self.lock:
            self._process(evidence_id)
            if allow_remote:
                self.sync_live(evidence_id)
            # A delayed progress report can complete the evidence for an already
            # received stop. Only insufficient, unresolved evidence is reconsidered.
            with self.database.sessions() as session:
                incoming = require(session, Evidence, evidence_id)
                if incoming.event == 'playback.stop' or not incoming.session_id:
                    return
                rows = list(session.scalars(select(Evidence).where(Evidence.server_id == incoming.server_id,
                    Evidence.user_id == incoming.user_id, Evidence.item_id == incoming.item_id,
                    Evidence.session_id == incoming.session_id, Evidence.mapping_id == incoming.mapping_id,
                    Evidence.mapping_revision == incoming.mapping_revision).limit(4001)))
                ids = [r.id for r in rows if r.state == 'pending' and r.reason == 'insufficient_evidence'
                    and r.event == 'playback.stop' and coverage(rows, r)][:10]
            for identity in ids:
                with self.database.sessions.begin() as session:
                    row = session.get(Evidence, identity)
                    if row.state != 'pending' or row.reason != 'insufficient_evidence':
                        continue
                    row.state = 'queued'
                self._process(identity)
                if allow_remote:
                    self.sync_live(identity)

    def _process(self, evidence_id):
        # Bounded read-only identity/scope check only for terminal events.
        with self.database.sessions() as session:
            row = require(session, Evidence, evidence_id)
            if row.state != 'queued':
                return
            terminal = row.event == 'playback.stop'
            mapping = session.get(Mapping, row.mapping_id) if row.mapping_id else None
        scope_ok = False
        if terminal and mapping:
            try:
                with self.media.lock:
                    self.verify_mapping(mapping)
                scope_ok = True
            except ApiError:
                scope_ok = False
        with self.database.sessions() as session:
            session.execute(text('BEGIN IMMEDIATE'))
            row = require(session, Evidence, evidence_id)
            if row.state != 'queued':
                return
            mapping = self.current_mapping(session, row.item_id)
            pref = session.get(Preference, 1)
            row.state, row.reason = ('pending', 'insufficient_evidence') if terminal else ('ignored', 'progress_only')
            row.revision += 1
            if not mapping or mapping.id != row.mapping_id or mapping.revision != row.mapping_revision:
                row.state, row.reason = ('pending', 'mapping_required') if terminal else ('ignored', 'mapping_required')
            elif not pref or not pref.enabled or pref.context_hash != self.collection_context():
                row.state, row.reason = 'pending' if terminal else 'ignored', 'collection_disabled'
            elif terminal and not scope_ok:
                row.reason = 'source_unavailable'
            elif terminal:
                points = list(session.scalars(select(Evidence).where(Evidence.server_id == row.server_id,
                    Evidence.user_id == row.user_id, Evidence.item_id == row.item_id, Evidence.session_id == row.session_id,
                    Evidence.mapping_id == row.mapping_id, Evidence.mapping_revision == row.mapping_revision)
                    .order_by(Evidence.occurred_at).limit(4001))) if row.session_id else []
                # A playback session yields one completion, independent of notification timestamp variations.
                prior = next((p for p in points if p.id != row.id and p.event == 'playback.stop' and p.state in {'recorded', 'ignored'}
                    and p.reason != 'progress_only'), None)
                if prior:
                    row.state, row.reason, row.record_ids = 'ignored', 'session_duplicate', []
                elif pref.auto_record and coverage(points, row):
                    self.create_records(session, row, {'precision': 'exact', 'value': row.occurred_at, 'timezone': 'UTC'})
            # Keep partial resume evidence separate; never overwrite a manual anchor.
            if mapping and row.mapping_id == mapping.id and row.mapping_revision == mapping.revision and not terminal and row.position_ticks is not None and len(mapping.episode_ids) == 1 and row.occurred_at:
                run_id, ambiguous = applicable_run(session, mapping.work_id, row.occurred_at)
                anchor = session.scalar(select(ResumePoint).where(ResumePoint.work_id == mapping.work_id, ResumePoint.run_id == run_id))
                if anchor is None and not ambiguous and pref and pref.enabled and pref.context_hash == self.collection_context():
                    session.add(ResumePoint(id=str(uuid4()), work_id=mapping.work_id, run_id=run_id,
                        episode_id=mapping.episode_ids[0], position_seconds=row.position_ticks / TICKS, revision=1,
                        source='emby', updated_at=row.occurred_at))
                elif anchor and anchor.source == 'emby' and pref and pref.enabled and pref.context_hash == self.collection_context() and datetime.fromisoformat(row.occurred_at) > datetime.fromisoformat(anchor.updated_at):
                    anchor.episode_id, anchor.position_seconds = mapping.episode_ids[0], row.position_ticks / TICKS
                    anchor.revision, anchor.updated_at = anchor.revision + 1, row.occurred_at
            session.commit()

    def sync_live(self, evidence_id):
        with self.database.sessions() as session:
            row = require(session, Evidence, evidence_id)
            pref = session.get(Preference, 1)
            if (not pref or not pref.enabled or pref.context_hash != self.collection_context() or not pref.sync_episodes or row.state != 'recorded'
                    or row.reason != 'coverage_v1' or not row.episode_ids or row.remote_error or row.remote_operation_id):
                return
            work_id, ids = row.work_id, row.episode_ids
            # Claim once BEFORE network: a crash here cannot silently retry a remote write.
            row.remote_error = 'NOT_SYNCED'
            session.commit()
        try:
            chapters = self.collections.watching.episodes(work_id, limit=1, offset=0)
            status, body = self.collections.watching.episode_write(work_id, EpisodeInput(episode_ids=ids,
                status='completed', expected_episode_revision=chapters['episode_revision']), str(uuid4()))
            with self.database.sessions.begin() as session:
                row = session.get(Evidence, evidence_id)
                row.remote_operation_id = body.get('operation_id') or body.get('error', {}).get('operation_id')
                row.remote_error = body.get('error', {}).get('code') if status >= 400 else 'REMOTE_UNCERTAIN' if status == 202 else None
        except ApiError as error:
            with self.database.sessions.begin() as session:
                session.get(Evidence, evidence_id).remote_error = error.code

    def recover(self):
        # Interrupted terminal processing is surfaced for review, never replayed remotely.
        if not self.database.is_ready():
            return
        with self.database.sessions.begin() as session:
            for row in session.scalars(select(Evidence).where(Evidence.state == 'queued')):
                row.state = 'pending' if row.event == 'playback.stop' else 'ignored'
                row.reason, row.revision = 'restart_review', row.revision + 1

    def resolve(self, evidence_id, value):
        with self.lock, self.database.sessions() as session:
            session.execute(text('BEGIN IMMEDIATE'))
            row = require(session, Evidence, evidence_id)
            revision(row, value.expected_revision)
            if row.state != 'pending':
                raise ApiError(409, 'EVIDENCE_RESOLVED', '记录已经处理，请刷新查看。')
            if value.action == 'ignore':
                row.state, row.reason = 'ignored', 'user_ignored'
            else:
                if (row.server_id, row.user_id) != (self.settings.emby_watch_server_id, self.settings.emby_watch_user_id):
                    raise ApiError(409, 'IDENTITY_CHANGED', '此证据属于原观看身份，请切回原身份核对或忽略。')
                mapping = self.current_mapping(session, row.item_id)
                if not mapping:
                    raise ApiError(409, 'MAPPING_REQUIRED', '请先在作品详情确认此媒体的章节对应。')
                if row.mapping_id and (row.mapping_id != mapping.id or row.mapping_revision != mapping.revision):
                    raise ApiError(409, 'MAPPING_CHANGED', '旧证据的映射已改变，请忽略后手动补录，避免改写旧对应。')
                row.work_id, row.mapping_id, row.mapping_revision, row.episode_ids = mapping.work_id, mapping.id, mapping.revision, mapping.episode_ids
                if value.action == 'link':
                    records = [require(session, WatchRecord, key) for key in value.record_ids]
                    if (any(r.work_id != row.work_id or r.retracted for r in records)
                            or sorted(r.episode_id for r in records if r.episode_id is not None) != sorted(row.episode_ids)
                            or (not row.episode_ids and (len(records) != 1 or records[0].kind != 'work_completed'))):
                        raise ApiError(422, 'RECORD_MISMATCH', '请选择此作品中覆盖相同章节的有效记录。')
                    row.record_ids, row.state, row.reason = value.record_ids, 'recorded', 'linked_by_user'
                else:
                    self.create_records(session, row, value.watch_time.model_dump(mode='json') if value.watch_time else UNKNOWN, explicit=True)
                row.remote_error = 'NOT_SYNCED' if row.episode_ids else None
            row.revision += 1
            session.commit()
            return view(row, dto.Evidence)

    def preview_hash(self, session):
        mappings = list(session.scalars(select(Mapping).where(Mapping.active.is_(True))))
        return digest([self.settings.emby_watch_server_id, self.settings.emby_watch_user_id,
            self.media.fingerprint, [(m.id, m.revision, binding_signature(bindings(session, m.work_id))) for m in sorted(mappings, key=lambda m: m.id)]])

    def preview(self):
        with self.lock, self.media.lock:
            if not self.configured:
                raise ApiError(503, 'NOT_CONFIGURED', '尚未配置 Emby 观看服务器与用户。')
            with self.database.sessions() as session:
                fingerprint = self.preview_hash(session)
                mappings = list(session.scalars(select(Mapping).where(Mapping.server_id == self.settings.emby_watch_server_id,
                    Mapping.user_id == self.settings.emby_watch_user_id, Mapping.active.is_(True))))
            if not mappings:
                raise ApiError(409, 'MAPPING_REQUIRED', '尚无已确认的媒体／章节对应，未读取 Emby 旧记录。请先在作品的「Emby 章节对应」中核对；电影对应整部。')
            if len(mappings) > MAX_MAPPINGS:
                raise ApiError(422, 'LIMIT_EXCEEDED', '媒体映射超出单次核对上限。')
            provider, server, libraries = self.context()
            items, parents, deadline = [], {}, time.monotonic() + 45
            for mapping in mappings:
                item = self.verify_mapping(mapping, context=(provider, server, libraries), parents=parents, deadline=deadline)
                if item.UserData and item.UserData.Played:
                    items.append(dict(work_id=mapping.work_id, item_id=mapping.item_id, name=mapping.item_name,
                        episode_ids=mapping.episode_ids, mapping_id=mapping.id, mapping_revision=mapping.revision))
            self.media.verify_server(provider, server)
            with self.database.sessions() as session:
                session.execute(text('BEGIN IMMEDIATE'))
                if fingerprint != self.preview_hash(session):
                    raise ApiError(409, 'PREVIEW_STALE', '映射已改变，请重新预览。')
                row = Preview(id=str(uuid4()), context_hash=fingerprint,
                    expires_at=(datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat().replace('+00:00', 'Z'), items=items)
                session.add(row)
                session.commit()
                return self.preview_page(row, checked_media=len(mappings))

    @staticmethod
    def preview_page(row, limit=24, offset=0, checked_media=0):
        return dict(source='emby', preview_id=row.id, expires_at=row.expires_at,
            items=row.items[offset:offset + limit], total=len(row.items), limit=limit, offset=offset, checked_media=checked_media)

    def read_preview(self, preview_id, limit=24, offset=0):
        with self.database.sessions() as session:
            row = require(session, Preview, preview_id)
            self.check_preview(session, row)
            count = session.scalar(select(func.count()).select_from(Mapping).where(Mapping.active.is_(True),
                Mapping.server_id == self.settings.emby_watch_server_id, Mapping.user_id == self.settings.emby_watch_user_id))
            return self.preview_page(row, limit, offset, count)

    def check_preview(self, session, row):
        if datetime.fromisoformat(row.expires_at) <= datetime.now(timezone.utc):
            raise ApiError(409, 'PREVIEW_EXPIRED', '预览已过期，请重新预览。')
        if row.context_hash != self.preview_hash(session):
            raise ApiError(409, 'PREVIEW_STALE', '观看身份或映射已改变，请重新预览。')

    def apply_preview(self, preview_id, request_key):
        with self.lock, self.database.sessions() as session:
            session.execute(text('BEGIN IMMEDIATE'))
            receipt = session.get(EmbyWatchRequest, request_key)
            if receipt:
                if receipt.preview_id != preview_id:
                    raise ApiError(409, 'IDEMPOTENCY_CONFLICT', '请求编号已用于其他导入。')
                return receipt.result_body
            if session.get(HistoryMutation, request_key) or session.get(HistoryImportRequest, request_key) or session.scalar(
                    select(Operation.id).where(Operation.request_key == request_key)):
                raise ApiError(409, 'IDEMPOTENCY_CONFLICT', '请求编号已用于其他修改。')
            row = require(session, Preview, preview_id)
            if row.result_body:
                result = row.result_body | {'local_result': 'unchanged'}
                session.add(EmbyWatchRequest(request_key=request_key, preview_id=preview_id, result_body=result, created_at=utc_now()))
                session.commit()
                return result
            self.check_preview(session, row)
            created = 0
            for item in row.items:
                key = digest(['import', self.settings.emby_watch_server_id, self.settings.emby_watch_user_id, item['item_id']])
                if session.scalar(select(Evidence.id).where(Evidence.dedupe_key == key)):
                    continue
                session.add(Evidence(id=str(uuid4()), dedupe_key=key, server_id=self.settings.emby_watch_server_id,
                    user_id=self.settings.emby_watch_user_id, item_id=item['item_id'], work_id=item['work_id'],
                    mapping_id=item['mapping_id'], mapping_revision=item['mapping_revision'], episode_ids=item['episode_ids'],
                    source='import', event='played_summary', occurred_at=None, received_at=utc_now(), paused=False,
                    state='pending', reason='summary_only', record_ids=[], revision=1))
                created += 1
            row.applied_at = utc_now()
            row.result_body = dict(source='emby', local_result='saved', created=created, kept=len(row.items) - created)
            session.add(EmbyWatchRequest(request_key=request_key, preview_id=preview_id, result_body=row.result_body, created_at=utc_now()))
            session.commit()
            return row.result_body
