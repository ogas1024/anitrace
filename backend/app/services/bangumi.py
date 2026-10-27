"""Single-process collection coordination; network never runs in a DB transaction."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
import threading
import time
from uuid import uuid4

from sqlalchemy import func, select

from app.api.errors import ApiError
from app.api.schemas import CollectionStatus, WorkCard, WorkPageResult
from app.db.models import CollectionSnapshot, Operation, ProviderState, Work
from app.providers.bangumi import Bangumi, ProviderError, Subject
from app.services.resources import get_work, utc_now


def card(session, work_id):
    return WorkCard.model_validate(get_work(session, work_id).model_dump()).model_dump(mode='json')


def cache_subject(session, subject: Subject, *, full=False):
    if subject.type != 2:
        raise ProviderError()
    work = session.scalar(select(Work).where(Work.bangumi_subject_id == subject.id))
    now = utc_now()
    if work is None:
        work = Work(id=str(uuid4()), bangumi_subject_id=subject.id, name=subject.name, name_cn=subject.name_cn,
                    summary='', metadata_checked_at='1970-01-01T00:00:00Z', created_at=now)
        session.add(work)
        session.flush()
        session.add(CollectionSnapshot(work_id=work.id, present=False, status=None, revision=0, missing_runs=0))
    work.name, work.name_cn = subject.name, subject.name_cn
    work.image_url, work.air_date = subject.image_url, subject.date or None
    if full:
        work.summary = subject.summary or ''
        work.metadata_checked_at = now
    elif not work.summary:
        work.summary = subject.short_summary
    if subject.rating:
        work.score = subject.rating.score if subject.rating.total > 0 else None
        work.rank = subject.rating.rank if subject.rating.rank and subject.rating.rank > 0 else None
    else:
        work.score = subject.score if subject.score and subject.score > 0 else None
        work.rank = subject.rank if subject.rank and subject.rank > 0 else None
    session.flush()
    return work


def apply_snapshot(row, status, *, explicit=False):
    from sqlalchemy.orm import object_session
    from app.services.history import reconcile_run
    if row.status == 'completed' and status == 'watching':
        row.history_hint = 'rewatch_or_state_correction'
    elif status != 'watching':
        row.history_hint = None
    reconcile_run(object_session(row), row.work_id, status)
    present = status is not None
    if explicit or (row.present, row.status) != (present, status):
        row.revision += 1
    row.present, row.status, row.confirmed_at = present, status, utc_now()
    row.missing_runs = 0
    if present and row.first_collected_locally_at is None:
        row.first_collected_locally_at = utc_now()


def page(session, status, q, media, limit, offset):
    criteria = [CollectionSnapshot.present.is_(True), CollectionSnapshot.status == status]
    if q:
        criteria.append(Work.name.contains(q, autoescape=True) | Work.name_cn.contains(q, autoescape=True))

    stmt = select(Work.id).join(CollectionSnapshot).where(*criteria)
    ordered = stmt.order_by(CollectionSnapshot.first_collected_locally_at.desc(), Work.id)
    if media == 'all':
        total = session.scalar(select(func.count()).select_from(stmt.subquery()))
        ids = session.scalars(ordered.limit(limit).offset(offset)).all()
        items = [card(session, key) for key in ids]
    else:
        # Local collection only: filter the full set before slicing, never the upstream search.
        from app.services.media_state import media_for_work
        ids = [key for key in session.scalars(ordered) if media_for_work(session, key)[2].state == media]
        total = len(ids)
        items = [card(session, key) for key in ids[offset:offset + limit]]
    return WorkPageResult(items=items, total=total, limit=limit, offset=offset)


class Collections:
    def __init__(self, database, settings, provider=None):
        self.database, self.settings = database, settings
        self.provider = provider
        self.lock = threading.Lock()
        self.metadata_lock = threading.Lock()
        self.queue_lock = threading.Lock()
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='anitrace-bangumi')
        self.stop = threading.Event()
        self.worker = None
        self.confirm_attempts: dict[str, int] = {}
        self.confirm_due: dict[str, float] = {}
        self.fingerprint = hashlib.sha256((settings.bangumi_token or '').encode()).hexdigest()
        from app.services.watching import WatchingActions
        self.watching = WatchingActions(self)

    def require_provider(self):
        if self.provider is None:
            if not self.settings.bangumi_token:
                raise ApiError(503, 'NOT_CONFIGURED', '尚未配置 Bangumi 连接。')
            self.provider = Bangumi(self.settings.bangumi_token, self.settings.bangumi_user_agent, use_env_proxy=self.settings.bangumi_use_env_proxy)
        return self.provider

    def start(self):
        if not self.settings.auto_sync or not self.settings.bangumi_token or not self.database.is_ready():
            return
        self.require_provider()
        def run():
            next_sync = 0.0
            while not self.stop.is_set():
                try:
                    provider = self.require_provider()
                    if time.monotonic() >= next_sync and not provider.auth_failed:
                        self.enqueue_sync(manual=False)
                        next_sync = time.monotonic() + self.settings.sync_interval_seconds
                    if not provider.auth_failed:
                        self.confirm_pending(automatic=True)
                except Exception:
                    logging.getLogger(__name__).error('bangumi background cycle failed')
                self.stop.wait(30)
        if self.provider and self.database.is_ready():
            with self.database.sessions() as session:
                state = session.get(ProviderState, 'bangumi')
                if state.error_code in {'PROVIDER_AUTH_FAILED', 'IDENTITY_CHANGED'} and state.config_fingerprint == self.fingerprint:
                    self.provider.auth_failed = True
        self.worker = threading.Thread(target=run, name='anitrace-scheduler', daemon=True)
        self.worker.start()

    def close(self):
        self.stop.set()
        if self.worker:
            self.worker.join()
        self.executor.shutdown(wait=True, cancel_futures=False)
        if self.provider:
            self.provider.close()

    def identity(self, *, deadline=None):
        provider = self.require_provider()
        identity = provider.me(deadline=deadline)
        with self.database.sessions() as session:
            state = session.get(ProviderState, 'bangumi')
            if state.identity is not None and state.identity != str(identity.id):
                state.error_code = 'IDENTITY_CHANGED'
                session.commit()
                provider.auth_failed = True
                raise ApiError(503, 'IDENTITY_CHANGED', 'Bangumi 账号与已有数据不一致，请检查连接。')
            state.identity, state.account_label = str(identity.id), identity.username
            session.commit()
        return identity

    def enqueue_sync(self, *, manual=True):
        provider = self.require_provider()
        with self.queue_lock:
            with self.database.sessions() as session:
                active = session.scalar(select(Operation).where(Operation.kind == 'bangumi_sync', Operation.state.in_(['queued', 'running'])))
                if active:
                    return active.id
                operation = Operation(id=str(uuid4()), kind='bangumi_sync', state='queued', created_at=utc_now())
                session.add(operation)
                session.commit()
                key = operation.id
            if manual:
                provider.auth_failed = False
            self.executor.submit(self.sync, key, manual=manual)
            return key

    def sync(self, operation_id, *, manual=True):
        # Serialize scans and writes; lock wait happens before any DB transaction.
        with self.lock:
            try:
                with self.database.sessions() as session:
                    operation = session.get(Operation, operation_id)
                    operation.state = 'running'
                    session.get(ProviderState, 'bangumi').last_attempt_at = utc_now()
                    session.commit()
                identity = self.identity()
                provider = self.require_provider()
                rows, total, offset = {}, None, 0
                while True:
                    if self.stop.is_set():
                        raise ApiError(503, 'SYNC_INTERRUPTED', '同步中断，保留上次完整收藏。')
                    result = provider.collections(identity.username, offset)
                    if total is None:
                        total = result.total
                    if (result.total != total or result.offset != offset or not 1 <= result.limit <= 50 or
                            len(result.data) > result.limit or offset + len(result.data) > total or
                            (offset < total and not result.data)):
                        raise ProviderError(502, 'INCONSISTENT_SCAN', 'Bangumi 分页发生变化，保留上次完整收藏。')
                    for item in result.data:
                        if item.subject is None or item.subject.id != item.subject_id or item.subject.type != 2 or item.subject_id in rows:
                            raise ProviderError(502, 'INCONSISTENT_SCAN', 'Bangumi 分页重复或不完整，保留上次完整收藏。')
                        rows[item.subject_id] = item
                    offset += len(result.data)
                    if offset == total:
                        break
                # Atomic publication of the complete staged scan.
                with self.metadata_lock, self.database.sessions() as session:
                    found = set()
                    for item in rows.values():
                        work = cache_subject(session, item.subject)
                        found.add(work.id)
                        apply_snapshot(session.get(CollectionSnapshot, work.id), item.status)
                    for row in session.scalars(select(CollectionSnapshot).where(CollectionSnapshot.present.is_(True))):
                        if row.work_id not in found:
                            row.missing_runs += 1
                            if row.missing_runs >= 2:
                                apply_snapshot(row, None)
                    state = session.get(ProviderState, 'bangumi')
                    state.last_success_at, state.error_code = utc_now(), None
                    state.config_fingerprint = self.fingerprint
                    operation = session.get(Operation, operation_id)
                    operation.state, operation.finished_at = 'succeeded', utc_now()
                    session.commit()
            except Exception as error:
                code = error.code if isinstance(error, ApiError) else 'SYNC_FAILED'
                message = error.message if isinstance(error, ApiError) else '同步未完成，保留上次完整收藏。'
                with self.database.sessions() as session:
                    operation = session.get(Operation, operation_id)
                    operation.state, operation.finished_at = 'failed', utc_now()
                    operation.error_code, operation.error_message = code, message
                    session.get(ProviderState, 'bangumi').error_code = code
                    session.commit()
                return
            try:
                self._confirm_pending_locked(automatic=not manual)
                self.watching.confirm_locked(automatic=not manual)
                if not manual:
                    self.watching.refresh_active_locked()
            except Exception:
                # Confirmation failure cannot turn a published complete scan into a failed scan.
                logging.getLogger(__name__).error('bangumi read confirmation failed')

    def work_by_subject(self, subject_id):
        with self.database.sessions() as session:
            work = session.scalar(select(Work).where(Work.bangumi_subject_id == subject_id))
            if work and work.metadata_checked_at > (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat().replace('+00:00', 'Z'):
                return get_work(session, work.id)
        return self.fetch_detail(subject_id)

    def fetch_detail(self, subject_id):
        with self.metadata_lock:
            subject = self.require_provider().subject(subject_id)
            with self.database.sessions() as session:
                work = cache_subject(session, subject, full=True)
                session.commit()
                return get_work(session, work.id)

    def search(self, q, limit, offset):
        result = self.require_provider().search(q, limit, offset)
        with self.metadata_lock, self.database.sessions() as session:
            # Search returns a short summary, not a complete subject payload.
            # Opening a result must still fetch the full Bangumi detail.
            works = [cache_subject(session, subject) for subject in result.data]
            session.commit()
            return WorkPageResult(items=[card(session, work.id) for work in works], total=result.total, limit=limit, offset=offset)

    def _existing(self, key, digest):
        with self.database.sessions() as session:
            operation = session.scalar(select(Operation).where(Operation.request_key == key))
            if operation:
                if operation.payload_hash != digest:
                    raise ApiError(409, 'IDEMPOTENCY_CONFLICT', '请求编号已用于其他修改。')
                return self.response(operation, session)
        return None

    def response(self, operation, session):
        if operation.result_body is not None:
            return operation.result_http_status, operation.result_body
        from app.api.foundation import operation_result
        return 202, operation_result(operation, session).model_dump(mode='json')

    def finish(self, operation_id, *, status=None, error=None, uncertain=False, explicit=False):
        with self.database.sessions() as session:
            operation = session.get(Operation, operation_id)
            if status is not None or (error is None and not uncertain):
                apply_snapshot(session.get(CollectionSnapshot, operation.work_id), status, explicit=explicit)
            operation.state = 'uncertain' if uncertain else 'failed' if error else 'succeeded'
            operation.finished_at = None if uncertain else utc_now()
            operation.error_code = error.code if error else None
            operation.error_message = error.message if error else None
            if uncertain:
                operation.result_http_status = 202
                operation.result_body = None
            elif error:
                operation.result_http_status = error.status
                operation.result_body = {'error': {'code': error.code, 'message': error.message, 'operation_id': operation_id}}
            else:
                operation.result_http_status = 200
                operation.result_body = {'work': card(session, operation.work_id), 'operation_id': operation_id}
            session.commit()
            return self.response(operation, session)

    def write(self, work_id: str, status: CollectionStatus, revision: int, key: str):
        digest = hashlib.sha256(json.dumps([work_id, status, revision]).encode()).hexdigest()
        previous = self._existing(key, digest)
        if previous:
            return previous
        if not self.lock.acquire(blocking=False):
            raise ApiError(409, 'BUSY', '正在同步或确认收藏，请稍后再试。')
        operation_id = None
        transmitted = False
        try:
            previous = self._existing(key, digest)
            if previous:
                return previous
            provider = self.require_provider()
            with self.database.sessions() as session:
                work = session.get(Work, work_id)
                if work is None:
                    raise ApiError(404, 'NOT_FOUND', '找不到这个条目。')
                subject_id = work.bangumi_subject_id
                row = session.get(CollectionSnapshot, work_id)
                current = row.status if row else None
                if revision != (row.revision if row else 0):
                    raise ApiError(409, 'REVISION_CONFLICT', '状态已变化，请刷新后重新选择。')
                from app.db.models import HistoryMutation, WatchIntent
                if session.get(HistoryMutation, key) or session.scalar(select(WatchIntent.id).where(WatchIntent.request_key == key)):
                    raise ApiError(409, 'IDEMPOTENCY_CONFLICT', '请求编号已用于观看记录。')
                state = session.get(ProviderState, 'bangumi')
                if not state.last_success_at or state.config_fingerprint != self.fingerprint:
                    raise ApiError(409, 'SYNC_REQUIRED', '请先完成一次 Bangumi 收藏同步。')
                if session.scalar(select(Operation.id).where(Operation.work_id == work_id, Operation.state.in_(['queued', 'running', 'uncertain']))):
                    raise ApiError(409, 'BUSY', '此前修改正在确认，请先刷新收藏。')
                if session.scalar(select(Operation.id).where(Operation.kind == 'bangumi_sync', Operation.state.in_(['queued', 'running']))):
                    raise ApiError(409, 'BUSY', '正在同步收藏，请稍后再试。')
                operation_id = str(uuid4())
                session.add(Operation(id=operation_id, kind='collection_write', state='running', request_key=key,
                    work_id=work_id, target_status=status, expected_revision=revision, payload_hash=digest, created_at=utc_now()))
                session.commit()  # Durable before the first possible upstream mutation.
            deadline = time.monotonic() + 30
            identity = self.identity(deadline=deadline)
            remote = provider.collection(identity.username, subject_id, deadline=deadline)
            actual = remote.status if remote else None
            if remote is None and current is not None:
                raise ProviderError(502, 'COLLECTION_UNREADABLE', '已有收藏不可读，请先同步确认权限和状态。')
            if actual != current:
                with self.database.sessions() as session:
                    apply_snapshot(session.get(CollectionSnapshot, work_id), actual)
                    session.commit()
                raise ApiError(409, 'STATE_CHANGED', 'Bangumi 状态已变化，请刷新后重新选择。')
            if actual != status:
                # At the transport boundary only explicit connect/pool errors are known unsent.
                try:
                    transmitted = True
                    provider.write(subject_id, status, exists=remote is not None, deadline=deadline)
                except ProviderError as error:
                    transmitted = error.uncertain
                    raise
                confirmed = provider.collection(identity.username, subject_id, deadline=deadline)
                if confirmed is None or confirmed.status != status:
                    raise ProviderError(uncertain=True)
            return self.finish(operation_id, status=status, explicit=True)
        except ApiError as error:
            if operation_id is None:
                raise
            if error.code in {'PROVIDER_AUTH_FAILED', 'IDENTITY_CHANGED', 'RATE_LIMITED'}:
                with self.database.sessions() as session:
                    session.get(ProviderState, 'bangumi').error_code = error.code
                    session.commit()
            return self.finish(operation_id, error=error, uncertain=transmitted or getattr(error, 'uncertain', False))
        except Exception:
            if operation_id is None:
                raise
            logging.getLogger(__name__).error('bangumi collection result persistence interrupted')
            return self.finish(operation_id, error=ApiError(503, 'RESULT_UNAVAILABLE', '修改结果暂时无法记录，请只读刷新确认。'), uncertain=True)
        finally:
            self.lock.release()

    def confirm_pending(self, *, automatic):
        if not self.lock.acquire(blocking=False):
            return
        try:
            self._confirm_pending_locked(automatic=automatic)
            self.watching.confirm_locked(automatic=automatic)
        finally:
            self.lock.release()

    def _confirm_pending_locked(self, *, automatic):
        with self.database.sessions() as session:
            operations = list(session.scalars(select(Operation).where(Operation.kind == 'collection_write', Operation.state.in_(['queued', 'running', 'uncertain']))))
        if not operations:
            return
        # Holding the provider lock proves no write handler is still executing.
        with self.database.sessions() as session:
            for operation in operations:
                if operation.state in {'queued', 'running'}:
                    stored = session.get(Operation, operation.id)
                    stored.state = 'uncertain'
                    stored.result_body, stored.result_http_status = None, 202
            session.commit()
        operations = [op for op in operations if not automatic or (self.confirm_attempts.get(op.id, 0) < 3 and time.monotonic() >= self.confirm_due.get(op.id, 0))]
        if not operations:
            return
        for op in operations:
            self.confirm_attempts[op.id] = self.confirm_attempts.get(op.id, 0) + 1
            self.confirm_due[op.id] = time.monotonic() + 30
        identity = self.identity()
        for operation in operations:
            try:
                with self.database.sessions() as session:
                    subject_id = session.get(Work, operation.work_id).bangumi_subject_id
                remote = self.require_provider().collection(identity.username, subject_id)
                if remote is None:
                    with self.database.sessions() as session:
                        snapshot = session.get(CollectionSnapshot, operation.work_id)
                        state = session.get(ProviderState, 'bangumi')
                        absent_confirmed = (not snapshot.present and state.last_success_at is not None and
                                            state.last_success_at >= operation.created_at and state.config_fingerprint == self.fingerprint)
                    if absent_confirmed:
                        self.finish(operation.id, error=ApiError(409, 'STATE_CHANGED', '完整同步未确认目标收藏，请刷新后重新选择。'))
                    continue  # A single 404 without a complete baseline does not prove absence.
                if remote.status == operation.target_status:
                    self.finish(operation.id, status=remote.status, explicit=True)
                else:
                    with self.database.sessions() as session:
                        apply_snapshot(session.get(CollectionSnapshot, operation.work_id), remote.status)
                        session.commit()
                    self.finish(operation.id, error=ApiError(409, 'STATE_CHANGED', '远端状态未确认为目标，请刷新后重新选择。'))
            except ApiError:
                continue
