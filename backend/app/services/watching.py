"""Explicit watching actions and chapter coordination on the collection lock.

Intent commits precede HTTP. Recovery only observes; no method here queues a write.
"""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import logging
import time
from uuid import uuid4

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.api.errors import ApiError
from app.api import history_schemas as dto
from app.db.models import (CollectionSnapshot, EpisodeSnapshot, HistoryImportRequest, EmbyWatchRequest, HistoryMutation, Operation,
    ProviderState, WatchBaseline, WatchEpisode, WatchIntent, WatchRecord, WatchRun, Work)
from app.providers.bangumi import Bangumi, ProviderError, RequestBudget
from app.services import history
from app.services.resources import utc_now

TARGETS = {'start': 'watching', 'rewatch': 'watching', 'resume': 'watching',
           'pause': 'on_hold', 'finish': 'completed', 'abandon': 'dropped'}
KINDS = {'start': 'started', 'rewatch': 'started', 'resume': 'resumed',
         'pause': 'paused', 'finish': 'work_completed', 'abandon': 'abandoned'}
PENDING = ['queued', 'running', 'uncertain']


def target_status(payload):
    return payload['status'] if payload['action'] == 'set_state' else TARGETS[payload['action']]


class WatchingActions:
    def __init__(self, collections):
        self.collections = collections
        self.database = collections.database

    @contextmanager
    def budget(self, seconds=30, attempts=24, *, read_timeout=None, operation_id=None):
        provider = self.collections.require_provider()
        if isinstance(provider, Bangumi):
            previous = getattr(provider.budgets, 'current', None)
            budget = RequestBudget(provider, seconds, attempts, read_timeout=read_timeout, operation_id=operation_id)
            if previous:
                budget.deadline = min(previous.deadline, budget.deadline)
                budget.remaining = min(previous.remaining, budget.remaining)
            provider.budgets.current = budget
            try:
                yield budget.deadline
            finally:
                if previous:
                    previous.remaining -= attempts - budget.remaining
                provider.budgets.current = previous
        else:
            yield time.monotonic() + seconds

    def ready(self, session):
        state = session.get(ProviderState, 'bangumi')
        if not state.last_success_at or state.config_fingerprint != self.collections.fingerprint:
            raise ApiError(409, 'SYNC_REQUIRED', '请先完成一次身份一致的 Bangumi 收藏同步。')

    def idle(self, session, work_id):
        if session.scalar(select(Operation.id).where(Operation.state.in_(PENDING),
                Operation.work_id == work_id)):
            raise ApiError(409, 'BUSY', '作品有未决修改，请先刷新确认。')

    def replay(self, session, key, digest):
        intent = session.scalar(select(WatchIntent).where(WatchIntent.request_key == key))
        other = session.scalar(select(Operation).where(Operation.request_key == key))
        mutation = session.get(HistoryMutation, key)
        if intent:
            if intent.payload_hash != digest:
                raise ApiError(409, 'IDEMPOTENCY_CONFLICT', '请求编号已用于其他动作。')
            return self.response(session, intent)
        if other or mutation or session.get(HistoryImportRequest, key) or session.get(EmbyWatchRequest, key):
            raise ApiError(409, 'IDEMPOTENCY_CONFLICT', '请求编号已用于其他修改。')
        return None

    def response(self, session, intent):
        if intent.result_body is not None:
            return intent.result_http_status, intent.result_body
        if intent.kind == 'watch_action' and intent.payload['action'] == 'set_state':
            from app.api.foundation import operation_result
            return 202, operation_result(session.get(Operation, intent.id), session).model_dump(mode='json')
        return 202, self.action_result(session, intent)

    def action_result(self, session, intent):
        snapshot = session.get(CollectionSnapshot, intent.work_id)
        return dict(intent_id=intent.id, local_result=intent.local_result,
            run=history.output(session.get(WatchRun, intent.run_id)) if intent.run_id else None,
            record=history.output(session.get(WatchRecord, intent.record_id)) if intent.record_id else None,
            operation_id=intent.id, collection=dict(present=snapshot.present,
                status=snapshot.status, revision=snapshot.revision))

    def create_intent(self, session, work_id, kind, payload, key, digest, *, run=None, record=None,
                      local='unchanged', intent_id=None):
        snapshot = session.get(CollectionSnapshot, work_id)
        intent = WatchIntent(id=intent_id or str(uuid4()), work_id=work_id, request_key=key, payload_hash=digest,
            kind=kind, payload=payload, run_id=run.id if run else record.run_id if record else None,
            record_id=record.id if record else None,
            local_result=local, created_at=utc_now(), remote_before=snapshot.status,
            episode_results=[], result_http_status=None, result_body=None)
        session.add(intent)
        target = target_status(payload) if kind == 'watch_action' else None
        expected = payload['expected_collection_revision'] if kind == 'watch_action' else payload['expected_episode_revision']
        operation_kind = 'collection_write' if kind == 'watch_action' and payload['action'] == 'set_state' else kind
        session.add(Operation(id=intent.id, kind=operation_kind, state='running', request_key=key,
            work_id=work_id, target_status=target, expected_revision=expected, payload_hash=digest,
            created_at=intent.created_at))
        return intent

    def set_state(self, work_id, status, revision, key, digest):
        from app.services import watching_state
        self.collections.require_provider()
        if not self.collections.lock.acquire(timeout=2):
            raise ApiError(409, 'BUSY', '正在同步或确认状态，请稍后再试。')
        try:
            with self.database.sessions() as session:
                session.execute(text('BEGIN IMMEDIATE'))
                previous = self.replay(session, key, digest)
                if previous:
                    return previous
                history.require(session, Work, work_id)
                snapshot = history.require(session, CollectionSnapshot, work_id)
                history.revision(snapshot, revision)
                self.ready(session)
                self.idle(session, work_id)
                payload, run = watching_state.prepare(session, work_id, status, snapshot)
                session.flush()
                intent = self.create_intent(session, work_id, 'watch_action', payload, key, digest, run=run, local='pending')
                session.commit()
                intent_id = intent.id
            return self.execute(intent_id)
        except IntegrityError:
            raise ApiError(409, 'HISTORY_CONFLICT', '状态或请求编号冲突，请刷新后核对。') from None
        finally:
            self.collections.lock.release()

    def action(self, work_id, value, key):
        payload = value.model_dump(mode='json')
        digest = history.digest_input('watch_action', work_id, payload)
        with self.database.sessions() as session:
            session.execute(text('BEGIN'))
            previous = self.replay(session, key, digest)
            if previous:
                return previous
        if not self.collections.lock.acquire(timeout=2):
            raise ApiError(409, 'BUSY', '正在同步或修改作品，请稍后再试。')
        try:
            with self.database.sessions() as session:
                session.execute(text('BEGIN IMMEDIATE'))
                previous = self.replay(session, key, digest)
                if previous:
                    return previous
                history.require(session, Work, work_id)
                self.idle(session, work_id)
                snapshot = session.get(CollectionSnapshot, work_id)
                history.revision(snapshot, value.expected_collection_revision)
                current = session.scalar(select(WatchRun).where(WatchRun.work_id == work_id,
                    WatchRun.state.in_(['active', 'paused'])))
                run = history.owned_run(session, work_id, value.run_id)
                record = None
                if value.action in {'start', 'rewatch'}:
                    if current:
                        raise ApiError(409, 'HISTORY_CONFLICT', '已有未结束轮次，请继续或明确结束本轮。')
                    if snapshot.status == 'completed' and not session.scalar(select(WatchBaseline.id).where(
                            WatchBaseline.work_id == work_id)) and not session.scalar(select(WatchRecord.id).where(
                            WatchRecord.work_id == work_id, WatchRecord.kind == 'work_completed',
                            WatchRecord.retracted.is_(False))):
                        baseline = WatchBaseline(id=str(uuid4()), work_id=work_id, revision=1,
                            source={'kind': 'bangumi_baseline', 'import_id': None})
                        history.set_time(baseline, dto.UNKNOWN)
                        session.add(baseline)
                    run = WatchRun(id=str(uuid4()), work_id=work_id, state='draft', result=None,
                        start_time=payload['watch_time'], end_time=dto.UNKNOWN, revision=1,
                        created_at=utc_now(), state_reason='explicit')
                    session.add(run)
                else:
                    if run:
                        history.revision(run, value.expected_revision)
                        if run.state == 'ended' or (value.action == 'pause' and run.state != 'active') or (
                                value.action == 'resume' and run.state != 'paused'):
                            raise ApiError(409, 'HISTORY_CONFLICT', '本轮状态已改变，不能执行此动作。')
                    elif current:
                        raise ApiError(409, 'HISTORY_CONFLICT', '请明确选择当前轮次。')
                    if run:
                        run.state = {'pause': 'paused', 'resume': 'active'}.get(value.action, 'ended')
                        run.result = {'finish': 'completed', 'abandon': 'abandoned'}.get(value.action)
                        if run.state == 'ended':
                            run.end_time = payload['watch_time']
                        run.state_reason = 'explicit'
                        run.revision += 1
                        history.valid_run(run)
                    record = history.new_record(session, work_id, KINDS[value.action],
                        payload['watch_time'], run.id if run else None)
                session.flush()
                intent = self.create_intent(session, work_id, 'watch_action', payload, key, digest,
                    run=run, record=record, local='pending' if value.action in {'start', 'rewatch'} else 'saved')
                session.commit()
                intent_id = intent.id
            return self.execute(intent_id)
        except IntegrityError:
            raise ApiError(409, 'HISTORY_CONFLICT', '轮次或请求编号冲突，请刷新后确认。') from None
        finally:
            self.collections.lock.release()

    def preflight(self, intent, deadline):
        with self.database.sessions() as session:
            self.ready(session)
            subject_id = history.require(session, Work, intent.work_id).bangumi_subject_id
        identity = self.collections.identity(deadline=deadline)
        provider = self.collections.require_provider()
        remote = provider.collection(identity.username, subject_id, deadline=deadline)
        actual = remote.status if remote else None
        if remote is None and intent.remote_before is not None:
            raise ProviderError(502, 'COLLECTION_UNREADABLE', '已有收藏不可读，请先刷新确认。')
        if actual != intent.remote_before:
            from app.services.bangumi import apply_snapshot
            with self.database.sessions.begin() as session:
                apply_snapshot(session.get(CollectionSnapshot, intent.work_id), actual, updated_at=remote.updated_at if remote else None)
            raise ApiError(409, 'STATE_CHANGED', 'Bangumi 状态已变化，请刷新后重新选择。')
        return provider, identity, subject_id, remote

    def execute(self, intent_id):
        self.collections.collection_generation += 1
        transmitted = False
        try:
            with self.database.sessions() as session:
                intent = history.require(session, WatchIntent, intent_id)
                if intent.kind == 'episode_write' and intent.local_result == 'saved':
                    self.idle_except(session, intent.work_id, intent.id)
                    history.revision(session.get(EpisodeSnapshot, intent.work_id),
                        intent.payload['expected_episode_revision'])
            # Five-state changes need at most three reads and one write. Share
            # a shorter foreground budget without reducing chapter budgets.
            budget = (self.budget(seconds=12, attempts=10, read_timeout=4, operation_id=intent_id)
                      if intent.kind == 'watch_action' and intent.payload['action'] == 'set_state'
                      else self.budget())
            with budget as deadline:
                provider, identity, subject_id, remote = self.preflight(intent, deadline)
                actual = remote.status if remote else None
                if intent.kind == 'episode_write':
                    return self.execute_episodes(intent, provider, identity, subject_id, remote, deadline)
                target = target_status(intent.payload)
                if actual != target:
                    transmitted = True
                    try:
                        provider.write(subject_id, target, exists=actual is not None, deadline=deadline)
                    except ProviderError as error:
                        transmitted = error.uncertain
                        raise
                    remote = provider.collection(identity.username, subject_id, deadline=deadline)
                    if remote is None or remote.status != target:
                        raise ProviderError(uncertain=True)
                return self.finish(intent_id, confirmed_collection=remote)
        except ApiError as error:
            uncertain = transmitted or getattr(error, 'uncertain', False)
            results = None
            if not uncertain:
                with self.database.sessions() as session:
                    stored = session.get(WatchIntent, intent_id)
                    results = [dict(row, state='failed', error_code=error.code)
                               if row['state'] == 'uncertain' else row for row in stored.episode_results]
            return self.finish(intent_id, error=error, uncertain=uncertain, episode_results=results)
        except Exception:
            # If result persistence was interrupted, retain the durable intention.
            logging.getLogger(__name__).error('watching result persistence interrupted: operation_id=%s', intent_id)
            return self.finish(intent_id, error=ApiError(503, 'RESULT_UNAVAILABLE',
                '结果暂时无法记录，请只读刷新确认。'), uncertain=True)

    def idle_except(self, session, work_id, intent_id):
        if session.scalar(select(Operation.id).where(Operation.id != intent_id, Operation.state.in_(PENDING),
                Operation.work_id == work_id)):
            raise ApiError(409, 'BUSY', '作品有其他未决修改，本地记录已保留。')

    def record_and_sync(self, work_id, value, key, *, action='record'):
        # The fact, creation key and remote intention commit in one local transaction.
        # A busy provider may prevent remote sync, never the local fact.
        claim = str(uuid4())
        status, body = history._mutate(self.database, self.collections, action, work_id, value, key, remote_claim=claim)
        intent_id = body['remote_operation_id']
        if intent_id != claim:
            return status, body
        with self.database.sessions() as session:
            operation = session.get(Operation, intent_id)
            if operation.state not in {'running', 'queued'}:
                return status, body
        if not self.collections.lock.acquire(blocking=False):
            self.finish(intent_id, error=ApiError(409, 'BUSY', '本地已保存，远端忙碌；请稍后显式同步。'),
                episode_results=self.failed_episodes(intent_id, 'BUSY'))
        else:
            try:
                # A simultaneous same-key request may have completed while waiting.
                with self.database.sessions() as session:
                    operation = session.get(Operation, intent_id)
                    execute = operation.state in {'running', 'queued'}
                if execute:
                    self.execute(intent_id)
            finally:
                self.collections.lock.release()
        with self.database.sessions.begin() as session:
            operation = session.get(Operation, intent_id)
            mutation = session.get(HistoryMutation, key)
            body = dict(mutation.result_body, remote_error=operation.error_code)
            mutation.result_body = body
        return status, body

    def failed_episodes(self, intent_id, code):
        with self.database.sessions() as session:
            return [dict(row, state='failed', error_code=code)
                    for row in session.get(WatchIntent, intent_id).episode_results]

    def finish(self, intent_id, *, confirmed_collection=None, error=None, uncertain=False, episode_results=None):
        from app.services.bangumi import apply_snapshot
        with self.database.sessions() as session:
            session.execute(text('BEGIN IMMEDIATE'))
            intent = history.require(session, WatchIntent, intent_id)
            operation = history.require(session, Operation, intent_id)
            state_change = intent.kind == 'watch_action' and intent.payload['action'] == 'set_state'
            accepted = error is None and not uncertain
            if state_change and accepted and intent.local_result == 'pending':
                from app.services import watching_state
                watching_state.apply(session, intent)
            if confirmed_collection is not None:
                apply_snapshot(session.get(CollectionSnapshot, intent.work_id), confirmed_collection.status,
                    updated_at=confirmed_collection.updated_at,
                    explicit=state_change and accepted, reconcile_history=not (state_change and accepted))
                if state_change and accepted:
                    session.get(CollectionSnapshot, intent.work_id).history_hint = None
            if intent.kind == 'watch_action' and not state_change and accepted and intent.local_result == 'pending':
                run = history.require(session, WatchRun, intent.run_id)
                if run.state != 'draft':
                    raise ApiError(409, 'HISTORY_CONFLICT', '待确认轮次已变化。')
                if session.scalar(select(WatchRun.id).where(WatchRun.work_id == intent.work_id,
                        WatchRun.state.in_(['active', 'paused']))):
                    raise ApiError(409, 'HISTORY_CONFLICT', '已有其他当前轮次，不能激活旧意图。')
                run.state, run.revision = 'active', run.revision + 1
                session.get(CollectionSnapshot, intent.work_id).history_hint = None
                record = history.new_record(session, intent.work_id, 'started', run.start_time, run.id)
                session.flush()
                intent.record_id, intent.local_result = record.id, 'saved'
            if episode_results is not None:
                intent.episode_results = episode_results
            operation.state = 'uncertain' if uncertain else 'failed' if error else 'succeeded'
            operation.finished_at = None if uncertain else utc_now()
            operation.error_code = error.code if error else None
            operation.error_message = error.message if error else None
            status = 202 if uncertain else error.status if error else 200
            if uncertain:
                if state_change:
                    from app.api.foundation import operation_result
                    body = operation_result(operation, session).model_dump(mode='json')
                else:
                    body = self.action_result(session, intent)
                intent.result_body, intent.result_http_status = None, None
                operation.result_body, operation.result_http_status = None, 202
            else:
                if error:
                    body = {'error': {'code': error.code, 'message': error.message, 'operation_id': intent_id}}
                elif state_change:
                    from app.services.bangumi import card
                    body = {'work': card(session, intent.work_id), 'operation_id': intent_id}
                else:
                    body = self.action_result(session, intent)
                intent.result_body, intent.result_http_status = body, status
                operation.result_body, operation.result_http_status = body, status
            session.commit()
            return status, body

    def publish_episodes(self, work_id, rows, collected):
        with self.database.sessions() as session:
            session.execute(text('BEGIN IMMEDIATE'))
            ids = [item['episode_id'] for item in rows]
            existing = {ep.episode_id: ep for ep in session.scalars(select(WatchEpisode).where(
                WatchEpisode.episode_id.in_(ids)))}
            for item in rows:
                episode = existing.get(item['episode_id'])
                if episode and episode.work_id != work_id:
                    raise ApiError(422, 'EPISODE_MISMATCH', '章节身份与作品不匹配。')
                if episode is None:
                    episode = WatchEpisode(episode_id=item['episode_id'], work_id=work_id)
                    session.add(episode)
                for field in ('episode_type', 'sort', 'name', 'name_cn'):
                    setattr(episode, field, item[field])
            snapshot = session.get(EpisodeSnapshot, work_id)
            if snapshot is None:
                snapshot = EpisodeSnapshot(work_id=work_id, revision=1)
                session.add(snapshot)
            elif snapshot.items != rows or snapshot.collected != collected:
                snapshot.revision += 1
            snapshot.items, snapshot.collected = rows, collected
            snapshot.checked_at, snapshot.refresh_error = utc_now(), None
            snapshot.config_fingerprint = self.collections.fingerprint
            session.commit()

    def refresh_locked(self, work_id, *, deadline=None, verify_identity=True):
        with self.database.sessions() as session:
            work = history.require(session, Work, work_id)
            snapshot = session.get(CollectionSnapshot, work_id)
            collected = bool(snapshot and snapshot.present)
            subject = work.bangumi_subject_id
        # Private chapter state always belongs to the current, verified account.
        if collected and verify_identity:
            self.collections.identity(deadline=deadline)
        rows = self.collections.require_provider().episodes(subject, collected=collected, deadline=deadline)
        self.publish_episodes(work_id, rows, collected)
        return rows

    def episodes(self, work_id, *, run_id=None, limit=100, offset=0, refresh=False):
        with self.database.sessions() as session:
            history.require(session, Work, work_id)
            if run_id:
                history.owned_run(session, work_id, run_id)
            old = session.get(EpisodeSnapshot, work_id)
            collected = session.get(CollectionSnapshot, work_id).present
            stale = self.stale(old, collected)
        if refresh or stale:
            if not self.collections.lock.acquire(timeout=15):
                raise ApiError(409, 'BUSY', '正在同步章节，请稍后再试。')
            try:
                # A waiter reuses the just-published result rather than fetching twice.
                with self.database.sessions() as session:
                    latest = session.get(EpisodeSnapshot, work_id)
                    needed = self.stale(latest, collected) or (refresh and (
                        old is None or latest is None or latest.checked_at == old.checked_at))
                if needed:
                    try:
                        with self.budget(15, 24) as deadline:
                            self.refresh_locked(work_id, deadline=deadline)
                    except ApiError as error:
                        with self.database.sessions.begin() as session:
                            latest = session.get(EpisodeSnapshot, work_id)
                            if latest is None:
                                raise
                            latest.refresh_error = error.code
            finally:
                self.collections.lock.release()
        with self.database.sessions() as session:
            snapshot = history.require(session, EpisodeSnapshot, work_id)
            if run_id is None:
                run_id = session.scalar(select(WatchRun.id).where(WatchRun.work_id == work_id,
                    WatchRun.state.in_(['active', 'paused'])))
            completed = {}
            for record in session.scalars(select(WatchRecord).where(WatchRecord.work_id == work_id,
                    WatchRecord.run_id == run_id, WatchRecord.kind == 'episode_completed', WatchRecord.retracted.is_(False))):
                completed.setdefault(record.episode_id, []).append(dict(id=record.id, revision=record.revision))
            rows = [dict(row, run_completed=bool(completed.get(row['episode_id'])), completed_records=completed.get(row['episode_id'], []))
                    for row in snapshot.items[offset:offset + limit]]
            return dict(items=rows, total=len(snapshot.items), limit=limit, offset=offset,
                episode_revision=snapshot.revision, checked_at=snapshot.checked_at,
                stale=bool(snapshot.refresh_error) or self.stale(snapshot, session.get(CollectionSnapshot, work_id).present),
                refresh_error=snapshot.refresh_error)

    def stale(self, snapshot, collected):
        if snapshot is None or snapshot.collected != collected or snapshot.config_fingerprint != self.collections.fingerprint:
            return True
        age = datetime.now(timezone.utc) - datetime.fromisoformat(snapshot.checked_at)
        return age > timedelta(minutes=15) if collected else age > timedelta(hours=24)

    def episode_write(self, work_id, value, key):
        payload = value.model_dump(mode='json')
        digest = history.digest_input('episode_write', work_id, payload)
        with self.database.sessions() as session:
            session.execute(text('BEGIN'))
            previous = self.replay(session, key, digest)
            if previous:
                return previous
        if not self.collections.lock.acquire(timeout=2):
            raise ApiError(409, 'BUSY', '正在同步或修改作品。')
        try:
            with self.database.sessions() as session:
                session.execute(text('BEGIN IMMEDIATE'))
                previous = self.replay(session, key, digest)
                if previous:
                    return previous
                history.require(session, Work, work_id)
                self.idle(session, work_id)
                snapshot = session.get(EpisodeSnapshot, work_id)
                history.revision(snapshot, value.expected_episode_revision)
                ids = {row['episode_id'] for row in snapshot.items} if snapshot else set()
                if not set(value.episode_ids) <= ids:
                    raise ApiError(422, 'EPISODE_MISMATCH', '请先读取此作品的完整章节并选择明确章节。')
                intent = self.create_intent(session, work_id, 'episode_write', payload, key, digest)
                intent.episode_results = [dict(episode_id=ep, state='uncertain', error_code=None) for ep in value.episode_ids]
                session.commit()
                intent_id = intent.id
            return self.execute(intent_id)
        finally:
            self.collections.lock.release()

    def read_target_episodes(self, intent, provider, subject_id, deadline):
        ids = intent.payload['episode_ids']
        if len(ids) == 1:
            ep = ids[0]
            with self.database.sessions() as session:
                snapshot = session.get(EpisodeSnapshot, intent.work_id)
                usable = (not self.stale(snapshot, True) and not snapshot.refresh_error and
                          any(row['episode_id'] == ep for row in snapshot.items))
            if usable:
                facts = provider.episode_collection(subject_id, ep, deadline=deadline)
                if facts is not None:
                    with self.database.sessions.begin() as session:
                        snapshot = session.get(EpisodeSnapshot, intent.work_id)
                        items = [row | facts if row['episode_id'] == ep else row for row in snapshot.items]
                        if items != snapshot.items:
                            snapshot.items = items
                            snapshot.revision += 1
                        # A single read does not renew the full snapshot's TTL.
                    return [dict(episode_id=ep, **facts)]
        return self.refresh_locked(intent.work_id, deadline=deadline, verify_identity=False)

    def execute_episodes(self, intent, provider, identity, subject_id, remote, deadline):
        if remote is None:
            raise ApiError(409, 'SYNC_REQUIRED', '作品尚未收藏，章节写回不可用。')
        with self.database.sessions() as session:
            if session.get(ProviderState, 'bangumi').episode_writes_blocked:
                raise ApiError(502, 'EPISODE_SIDE_EFFECT', '章节写入曾意外改变条目状态，已停用此路径。')
            snapshot = session.get(EpisodeSnapshot, intent.work_id)
            previous = {row['episode_id']: row['episode_status'] for row in snapshot.items} if snapshot else {}
        rows = self.read_target_episodes(intent, provider, subject_id, deadline)
        by_id = {row['episode_id']: row for row in rows}
        ids, status = intent.payload['episode_ids'], intent.payload['status']
        if not set(ids) <= by_id.keys():
            raise ApiError(422, 'EPISODE_MISMATCH', '目标章节不在当前作品中。')
        if any(by_id[ep]['episode_status'] not in (previous.get(ep), status) for ep in ids):
            raise ApiError(409, 'STATE_CHANGED', 'Bangumi 章节状态已变化，已保留实际快照，请重新选择。')
        diff = [ep for ep in ids if by_id[ep]['episode_status'] != status]
        results = [dict(episode_id=ep, state='failed' if ep in diff else 'unchanged',
                        error_code='NOT_ATTEMPTED' if ep in diff else None) for ep in ids]
        with self.database.sessions.begin() as session:
            session.get(WatchIntent, intent.id).episode_results = results
        if not diff:
            return self.finish(intent.id, confirmed_collection=remote, episode_results=results)
        for offset in range(0, len(diff), 100):
            batch = diff[offset:offset + 100]
            results = [dict(row, state='uncertain', error_code=None) if row['episode_id'] in batch else row for row in results]
            with self.database.sessions.begin() as session:
                session.get(WatchIntent, intent.id).episode_results = results
            try:
                provider.write_episodes(subject_id, batch, status, deadline=deadline)
            except ProviderError as error:
                if not error.uncertain:
                    results = [dict(row, state='failed', error_code=error.code) if row['episode_id'] in batch else row for row in results]
                return self.finish(intent.id, error=error,
                    uncertain=any(row['state'] == 'uncertain' for row in results), episode_results=results)
        # Any read or storage error after dispatch is uncertain, never a safe retry.
        try:
            return self.confirm_episodes(intent, identity, subject_id, deadline)
        except ApiError as error:
            return self.finish(intent.id, error=error, uncertain=True)

    def confirm_episodes(self, intent, identity, subject_id, deadline):
        provider = self.collections.require_provider()
        remote = provider.collection(identity.username, subject_id, deadline=deadline)
        if remote is None:
            raise ProviderError(uncertain=True)
        side_effect = remote.status != intent.remote_before
        if side_effect:
            # Persist the safety latch before any further reads can fail.
            from app.services.bangumi import apply_snapshot
            with self.database.sessions.begin() as session:
                session.get(ProviderState, 'bangumi').episode_writes_blocked = True
                session.get(WatchIntent, intent.id).episode_side_effect = True
                apply_snapshot(session.get(CollectionSnapshot, intent.work_id), remote.status, updated_at=remote.updated_at)
        rows = self.read_target_episodes(intent, provider, subject_id, deadline)
        by_id = {row['episode_id']: row for row in rows}
        with self.database.sessions() as session:
            latest = session.get(WatchIntent, intent.id)
            results = []
            for previous in latest.episode_results:
                ep = previous['episode_id']
                state = 'unchanged' if previous['state'] == 'unchanged' else 'confirmed'
                if ep not in by_id:
                    state = 'uncertain'
                elif by_id[ep]['episode_status'] != intent.payload['status']:
                    state = 'failed'
                results.append(dict(episode_id=ep, state=state,
                    error_code='STATE_CHANGED' if state == 'failed' else None))
        if side_effect:
            return self.finish(intent.id, error=ApiError(502, 'EPISODE_SIDE_EFFECT',
                '章节写入意外改变条目状态，已保留实际状态并停用此路径。'), episode_results=results)
        pending = any(row['state'] == 'uncertain' for row in results)
        failed = any(row['state'] == 'failed' for row in results)
        error = ApiError(409, 'STATE_CHANGED', '部分章节未确认为目标，请读取逐集结果。') if failed else None
        return self.finish(intent.id, confirmed_collection=remote, error=error,
                           uncertain=pending, episode_results=results)

    def confirm_locked(self, *, automatic, operation_id=None):
        with self.database.sessions() as session:
            pending = select(WatchIntent).join(Operation, Operation.id == WatchIntent.id).where(Operation.state.in_(PENDING))
            if operation_id:
                pending = pending.where(Operation.id == operation_id)
            intents = list(session.scalars(pending))
        for intent in intents:
            now = time.monotonic()
            if automatic and (self.collections.confirm_attempts.get(intent.id, 0) >= 3 or
                              now < self.collections.confirm_due.get(intent.id, 0)):
                continue
            self.collections.collection_generation += 1
            self.collections.confirm_attempts[intent.id] = self.collections.confirm_attempts.get(intent.id, 0) + 1
            self.collections.confirm_due[intent.id] = now + 30
            try:
                with self.budget() as deadline:
                    identity = self.collections.identity(deadline=deadline)
                    with self.database.sessions() as session:
                        subject_id = history.require(session, Work, intent.work_id).bangumi_subject_id
                    if intent.kind == 'episode_write':
                        self.confirm_episodes(intent, identity, subject_id, deadline)
                        continue
                    remote = self.collections.require_provider().collection(identity.username, subject_id, deadline=deadline)
                    if remote is None:
                        if intent.payload['action'] == 'set_state':
                            with self.database.sessions() as session:
                                snapshot = session.get(CollectionSnapshot, intent.work_id)
                                state = session.get(ProviderState, 'bangumi')
                                absent = (not snapshot.present and state.last_success_at is not None
                                    and state.last_success_at >= intent.created_at and state.config_fingerprint == self.collections.fingerprint)
                            if absent:
                                self.finish(intent.id, error=ApiError(409, 'STATE_CHANGED', '完整同步已确认当前未收藏；没有记录新的观看。'))
                        continue
                    if remote.status == target_status(intent.payload):
                        self.finish(intent.id, confirmed_collection=remote)
                    else:
                        self.finish(intent.id, confirmed_collection=remote, error=ApiError(409,
                            'STATE_CHANGED', '远端未确认目标状态；本地经历保留，请刷新后选择。'))
            except ApiError:
                continue

    def refresh_active(self):
        """Bounded optional chapter polling, sharing the existing scheduler/lock."""
        with self.database.sessions() as session:
            works = list(session.scalars(select(WatchRun.work_id).join(CollectionSnapshot,
                CollectionSnapshot.work_id == WatchRun.work_id).outerjoin(EpisodeSnapshot,
                EpisodeSnapshot.work_id == WatchRun.work_id).where(WatchRun.state == 'active',
                CollectionSnapshot.status == 'watching').order_by(EpisodeSnapshot.checked_at, WatchRun.work_id).limit(3)))
        if not works:
            return
        with self.budget(45, 30):
            for work_id in works:
                if not self.collections.lock.acquire(blocking=False):
                    return
                try:
                    with self.budget(15, 24) as deadline:
                        self.refresh_locked(work_id, deadline=deadline)
                except ApiError as error:
                    with self.database.sessions.begin() as session:
                        snapshot = session.get(EpisodeSnapshot, work_id)
                        if snapshot:
                            snapshot.refresh_error = error.code
                finally:
                    self.collections.lock.release()
