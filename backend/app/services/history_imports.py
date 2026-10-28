"""Bounded local import. No provider calls, inferred dates, or remote writes."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from uuid import uuid4

from sqlalchemy import select, text, update

from app.api.errors import ApiError
from app.api.history_schemas import UNKNOWN, WorkSummary
from app.db.models import (CollectionSnapshot, HistoryImport, HistoryImportIdentity,
    HistoryImportPreview, HistoryImportRequest, EmbyWatchRequest, HistoryMutation, Operation, ProviderState,
    ResumePoint, WatchBaseline, WatchIntent, WatchRecord, WatchRun, Work)
from app.services.history import set_time
from app.services.resources import utc_now

MAX_CANDIDATES = 10000


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
        separators=(',', ':')).encode()).hexdigest()


def state_snapshot(session, collections):
    state = session.get(ProviderState, 'bangumi')
    if (state is None or not state.identity or not state.last_success_at
            or state.config_fingerprint != collections.fingerprint
            or state.error_code in {'SYNC_REQUIRED', 'IDENTITY_CHANGED', 'PROVIDER_AUTH_FAILED'}):
        raise ApiError(409, 'SYNC_REQUIRED', '请先在设置完成身份一致的 Bangumi 收藏同步。')
    rows = session.execute(select(CollectionSnapshot.work_id, Work.bangumi_subject_id,
        CollectionSnapshot.present, CollectionSnapshot.status, CollectionSnapshot.revision,
        CollectionSnapshot.missing_runs).join(Work).order_by(CollectionSnapshot.work_id)).all()
    return state.identity, digest([state.identity, state.last_success_at, [list(row) for row in rows]])


def history_snapshot(session):
    parts = []
    for model in (WatchBaseline, WatchRun, WatchRecord, ResumePoint):
        parts.append([list(row) for row in session.execute(select(model.id, model.work_id,
            model.revision).order_by(model.id))])
    parts.append([list(row) for row in session.execute(select(HistoryImportIdentity.account_id,
        HistoryImportIdentity.work_id, HistoryImportIdentity.import_id).order_by(
        HistoryImportIdentity.account_id, HistoryImportIdentity.work_id))])
    return digest(parts)


def check_preview(session, collections, row):
    if row is None:
        raise ApiError(404, 'NOT_FOUND', '未找到预览，请重新预览。')
    if datetime.fromisoformat(row.expires_at) <= datetime.now(timezone.utc):
        raise ApiError(409, 'PREVIEW_EXPIRED', '预览已过期，请重新预览后确认。')
    # Identity drift invalidates an existing preview, even before the next full sync.
    state = session.get(ProviderState, 'bangumi')
    if state and state.identity != row.account_id:
        raise ApiError(409, 'PREVIEW_STALE', '账户已改变，请重新同步并预览。')
    account, snapshot = state_snapshot(session, collections)
    if account != row.account_id or snapshot != row.snapshot_hash or history_snapshot(session) != row.history_hash:
        raise ApiError(409, 'PREVIEW_STALE', '收藏或观看记录已改变，请重新预览后确认。')


def page(row, limit=24, offset=0):
    return dict(preview_id=row.id, expires_at=row.expires_at, counts=row.counts,
        items=row.items[offset:offset + limit], total=len(row.items), limit=limit, offset=offset)


def preview(database, collections):
    with database.sessions() as session:
        session.execute(text('BEGIN IMMEDIATE'))
        account, snapshot = state_snapshot(session, collections)
        works = list(session.scalars(select(Work).join(CollectionSnapshot).where(
            CollectionSnapshot.present.is_(True), CollectionSnapshot.status == 'completed')
            .order_by(Work.id).limit(MAX_CANDIDATES + 1)))
        if len(works) > MAX_CANDIDATES:
            raise ApiError(422, 'HISTORY_LIMIT_EXCEEDED', '看过的作品超过单次预览上限，请先缩小收藏范围。')
        baselines = set(session.scalars(select(WatchBaseline.work_id)))
        imported = set(session.scalars(select(HistoryImportIdentity.work_id).where(
            HistoryImportIdentity.account_id == account)))
        # Even a retracted completion suppresses inferred replacement history.
        completed = set(session.scalars(select(WatchRecord.work_id).where(WatchRecord.kind == 'work_completed')))
        completed.update(session.scalars(select(WatchRun.work_id).where(WatchRun.result == 'completed')))
        items, counts = [], dict(create_baseline=0, keep_existing=0, covered_by_history=0)
        for work in works:
            action = ('keep_existing' if work.id in baselines or work.id in imported else
                      'covered_by_history' if work.id in completed else 'create_baseline')
            counts[action] += 1
            items.append(dict(work=WorkSummary.model_validate({key: getattr(work, key)
                for key in WorkSummary.model_fields}).model_dump(mode='json'), action=action))
        now = utc_now()
        # Retain cheap expiry identities so an old link remains PREVIEW_EXPIRED.
        session.execute(update(HistoryImportPreview).where(HistoryImportPreview.expires_at <= now).values(items=[]))
        row = HistoryImportPreview(id=str(uuid4()), account_id=account, snapshot_hash=snapshot,
            history_hash=history_snapshot(session), items=items, counts=counts,
            expires_at=(datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat().replace('+00:00', 'Z'))
        session.add(row)
        session.commit()
        return page(row)


def read(database, collections, preview_id, limit, offset):
    with database.sessions() as session:
        session.execute(text('BEGIN'))
        row = session.get(HistoryImportPreview, preview_id)
        check_preview(session, collections, row)
        return page(row, limit, offset)


def apply(database, collections, preview_id, key):
    with database.sessions() as session:
        session.execute(text('BEGIN IMMEDIATE'))
        if session.get(EmbyWatchRequest, key):
            raise ApiError(409, 'IDEMPOTENCY_CONFLICT', '请求编号已用于 Emby 导入。')
        receipt = session.get(HistoryImportRequest, key)
        if receipt:
            if receipt.import_id != preview_id:
                raise ApiError(409, 'IDEMPOTENCY_CONFLICT', '请求编号已用于其他导入。')
            return receipt.result_body
        if (session.get(HistoryMutation, key) or session.scalar(select(Operation.id).where(Operation.request_key == key))
                or session.scalar(select(WatchIntent.id).where(WatchIntent.request_key == key))):
            raise ApiError(409, 'IDEMPOTENCY_CONFLICT', '请求编号已用于其他修改。')
        previous = session.get(HistoryImport, preview_id)
        if previous:
            result = dict(previous.result_body, local_result='unchanged')
        else:
            row = session.get(HistoryImportPreview, preview_id)
            check_preview(session, collections, row)
            result = dict(import_id=preview_id, local_result='saved', created=row.counts['create_baseline'],
                kept=row.counts['keep_existing'], covered=row.counts['covered_by_history'])
            session.add(HistoryImport(id=preview_id, created_at=utc_now(), result_body=result))
            session.flush()
            imported = set(session.scalars(select(HistoryImportIdentity.work_id).where(
                HistoryImportIdentity.account_id == row.account_id)))
            for item in row.items:
                work_id = item['work']['id']
                if item['action'] == 'create_baseline':
                    baseline = WatchBaseline(id=str(uuid4()), work_id=work_id, revision=1,
                        source=dict(kind='bangumi_baseline', import_id=preview_id))
                    set_time(baseline, UNKNOWN)
                    session.add(baseline)
                if work_id not in imported:
                    session.add(HistoryImportIdentity(account_id=row.account_id, work_id=work_id, import_id=preview_id))
        session.add(HistoryImportRequest(request_key=key, import_id=preview_id, result_body=result))
        session.commit()
        return result
