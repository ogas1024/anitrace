"""Local history transactions. Provider access is confined to identity preparation."""
from datetime import date, datetime, time
import hashlib
import json
from uuid import uuid4
from zoneinfo import ZoneInfo

from pydantic import ValidationError
from sqlalchemy import and_, func, literal, or_, select, text, union_all
from sqlalchemy.exc import IntegrityError

from app.api.errors import ApiError
from app.api import history_schemas as dto
from app.db.models import (CollectionSnapshot, EpisodeSnapshot, HistoryImportRequest, EmbyWatchRequest, HistoryMutation, ResumePoint, WatchBaseline,
                           WatchEpisode, WatchRecord, WatchRun, Work)
from app.services.resources import utc_now

MANUAL = {'kind': 'manual', 'import_id': None}


def require(session, model, key):
    value = session.get(model, key)
    if value is None:
        raise ApiError(404, 'NOT_FOUND', '未找到作品或观看记录。')
    return value


def revision(value, expected):
    if (value.revision if value is not None else 0) != expected:
        raise ApiError(409, 'REVISION_CONFLICT', '记录已改变，请刷新后重新确认。')


def owned_run(session, work_id, run_id):
    if run_id is None:
        return None
    run = require(session, WatchRun, run_id)
    if run.work_id != work_id or run.state == 'draft':
        raise ApiError(422, 'RUN_MISMATCH', '轮次不属于此作品或尚未激活。')
    return run


def owned_episode(session, work_id, episode_id):
    if episode_id is None:
        return
    row = session.get(WatchEpisode, episode_id)
    if row is None or row.work_id != work_id:
        raise ApiError(422, 'EPISODE_MISMATCH', '章节尚未核验或不属于此作品。')


def output(value):
    if value is None:
        return None
    model = {WatchBaseline: dto.Baseline, WatchRun: dto.Run,
             WatchRecord: dto.Record, ResumePoint: dto.ResumePoint}[type(value)]
    fields = {key: getattr(value, key) for key in model.model_fields if hasattr(value, key)}
    return model.model_validate(fields).model_dump(mode='json')


def set_time(row, value):
    row.watch_time = value
    row.time_lower, row.time_upper, row.date_lower, row.date_upper = dto.bounds(value)


def valid_run(run):
    try:
        output(run)
    except ValidationError:
        raise ApiError(422, 'VALIDATION_ERROR', '轮次起止时间或结束结果互相矛盾。') from None


def new_record(session, work_id, kind, watch_time, run_id=None, episode_id=None):
    record = WatchRecord(id=str(uuid4()), work_id=work_id, run_id=run_id, episode_id=episode_id,
                         kind=kind, recorded_at=utc_now(), source=MANUAL, revision=1, retracted=False)
    set_time(record, watch_time)
    session.add(record)
    return record


def terminal_records(session, run_id):
    return list(session.scalars(select(WatchRecord).where(WatchRecord.run_id == run_id,
        WatchRecord.retracted.is_(False), WatchRecord.kind.in_(['work_completed', 'abandoned']),
        func.coalesce(WatchRecord.source['work_completion_confirmed'].as_boolean(), True).is_(True))))


def recalculate_run(session, run_id):
    """A retracted/moved basis never reopens a run or changes remote state."""
    if run_id is None:
        return
    run = require(session, WatchRun, run_id)
    records = terminal_records(session, run_id)
    if len(records) > 1:
        raise ApiError(409, 'HISTORY_CONFLICT', '本轮已有有效的完成或放弃依据。')
    if records:
        record = records[0]
        state, result, end = 'ended', 'completed' if record.kind == 'work_completed' else 'abandoned', record.watch_time
    elif run.result in {'completed', 'abandoned'}:
        state, result, end = 'ended', 'unknown', dto.UNKNOWN
    else:
        return
    if (run.state, run.result, run.end_time) != (state, result, end):
        run.state, run.result, run.end_time = state, result, end
        run.revision += 1
    valid_run(run)


def digest_input(action, target, value):
    return hashlib.sha256(json.dumps([action, target, value], sort_keys=True,
        ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def previous(session, key, digest):
    row = session.get(HistoryMutation, key)
    if row:
        if row.payload_hash != digest:
            raise ApiError(409, 'IDEMPOTENCY_CONFLICT', '请求编号已用于其他历史修改。')
        return row.result_http_status, row.result_body
    return None


def prepare_episode(database, collections, work_id, episode_id):
    """One verified detail read; no HTTP while a write transaction is open."""
    with database.sessions() as session:
        work = require(session, Work, work_id)
        subject_id = work.bangumi_subject_id
        known = session.get(WatchEpisode, episode_id)
        if known:
            owned_episode(session, work_id, episode_id)
            return
    # Use the existing collection coordinator and provider cooldown/cache.
    if not collections.lock.acquire(timeout=15):
        raise ApiError(409, 'BUSY', '正在同步作品，请稍后重试章节核验。')
    try:
        with database.sessions() as session:
            known = session.get(WatchEpisode, episode_id)
            if known:
                owned_episode(session, work_id, episode_id)
                return
        remote = collections.require_provider().episode(episode_id)
        if remote.subject_id != subject_id:
            raise ApiError(422, 'EPISODE_MISMATCH', '章节不属于此作品。')
        with database.sessions.begin() as session:
            session.add(WatchEpisode(episode_id=episode_id, work_id=work_id,
                episode_type=remote.type, sort=remote.sort, name=remote.name, name_cn=remote.name_cn))
    finally:
        collections.lock.release()


def mutate(database, collections, action, target, value, key):
    try:
        if action in {'record', 'resume'} and value.sync_episode:
            return collections.watching.record_and_sync(target, value, key, action=action)
        return _mutate(database, collections, action, target, value, key)
    except IntegrityError:
        raise ApiError(409, 'HISTORY_CONFLICT', '观看依据或关联已存在冲突，请刷新后确认。') from None


def _mutate(database, collections, action, target, value, key, *, remote_claim=None):
    payload = value.model_dump(mode='json', exclude_unset=action in {'patch_record', 'patch_run'})
    if action == 'record' and not value.sync_episode:
        payload.pop('expected_episode_revision', None)
    if action == 'resume' and payload.get('watch_time') is None:
        # Legacy cumulative/bookmark requests must retain their original digests.
        payload.pop('watch_time', None)
    if action == 'resume' and not value.complete_through:
        # Preserve the digest of pre-existing bookmark requests for same-key recovery.
        for field in ('complete_through', 'sync_episode', 'expected_episode_revision'):
            payload.pop(field, None)
    digest = digest_input(action, target, payload)
    # Idempotent replays need neither a fresh revision nor a readable provider.
    with database.sessions() as session:
        # SQLite SELECTs otherwise observe different commits within this precheck.
        session.execute(text('BEGIN'))
        existing = previous(session, key, digest)
        if existing:
            return existing
        from app.db.models import Operation, WatchIntent
        if session.get(HistoryImportRequest, key) or session.get(EmbyWatchRequest, key) or session.scalar(select(Operation.id).where(Operation.request_key == key)) or session.scalar(
                select(WatchIntent.id).where(WatchIntent.request_key == key)):
            raise ApiError(409, 'IDEMPOTENCY_CONFLICT', '请求编号已用于其他修改。')
        if action in {'patch_record', 'retract'}:
            work_id = require(session, WatchRecord, target).work_id
        elif action == 'patch_run':
            work_id = require(session, WatchRun, target).work_id
        else:
            work_id = target
        require(session, Work, work_id)
        if payload.get('run_id') is not None:
            owned_run(session, work_id, payload['run_id'])
    if payload.get('episode_id') is not None:
        prepare_episode(database, collections, work_id, payload['episode_id'])
    with database.sessions() as session:
        # Serializes concurrent writers across threads AND SQLite connections.
        session.execute(text('BEGIN IMMEDIATE'))
        existing = previous(session, key, digest)
        if existing:
            return existing
        if session.get(HistoryImportRequest, key) or session.get(EmbyWatchRequest, key) or session.scalar(select(Operation.id).where(Operation.request_key == key)) or session.scalar(
                select(WatchIntent.id).where(WatchIntent.request_key == key)):
            raise ApiError(409, 'IDEMPOTENCY_CONFLICT', '请求编号已用于其他修改。')
        result = dto.MutationResult(local_result='saved').model_dump(mode='json')
        status = 200
        if action == 'baseline':
            row = session.scalar(select(WatchBaseline).where(WatchBaseline.work_id == work_id))
            revision(row, value.expected_revision)
            if row is None:
                row = WatchBaseline(id=str(uuid4()), work_id=work_id, revision=1, source=MANUAL)
                session.add(row)
                status = 201
            else:
                row.revision += 1
            set_time(row, payload['watch_time'])
            result['baseline'] = output(row)
        elif action == 'record':
            owned_run(session, work_id, value.run_id)
            owned_episode(session, work_id, value.episode_id)
            row = new_record(session, work_id, value.kind, payload['watch_time'], value.run_id, value.episode_id)
            session.flush()
            recalculate_run(session, row.run_id)
            result['record'] = output(row)
            result['run'] = output(session.get(WatchRun, row.run_id)) if row.run_id else None
            status = 201
            if value.sync_episode:
                remote_payload = dto.EpisodeInput(episode_ids=[value.episode_id], status='completed',
                    expected_episode_revision=value.expected_episode_revision).model_dump(mode='json')
                intent = collections.watching.create_intent(session, work_id, 'episode_write',
                    remote_payload, key, digest, record=row, local='saved', intent_id=remote_claim)
                intent.episode_results = [dict(episode_id=value.episode_id, state='uncertain', error_code=None)]
                result['remote_operation_id'] = intent.id
        elif action in {'patch_record', 'retract'}:
            row = require(session, WatchRecord, target)
            revision(row, value.expected_revision)
            if action == 'retract':
                if row.retracted:
                    result['local_result'] = 'unchanged'
                else:
                    row.retracted = True
                    row.revision += 1
                session.flush()
                recalculate_run(session, row.run_id)
            else:
                if row.retracted:
                    raise ApiError(409, 'HISTORY_CONFLICT', '已撤销记录不能恢复或修正，请另建明确记录。')
                old_run = row.run_id
                for field in ('watch_time', 'run_id', 'episode_id'):
                    if field in payload:
                        setattr(row, field, payload[field])
                owned_run(session, work_id, row.run_id)
                owned_episode(session, work_id, row.episode_id)
                if (row.kind == 'episode_completed') != (row.episode_id is not None):
                    raise ApiError(422, 'EPISODE_MISMATCH', '此记录的章节身份与类型不符。')
                set_time(row, row.watch_time)
                row.revision += 1
                session.flush()
                for run_id in {old_run, row.run_id}:
                    recalculate_run(session, run_id)
                if row.kind == 'started':
                    for run_id in {old_run, row.run_id} - {None}:
                        run = require(session, WatchRun, run_id)
                        starts = list(session.scalars(select(WatchRecord).where(WatchRecord.run_id == run_id,
                            WatchRecord.kind == 'started', WatchRecord.retracted.is_(False))))
                        if len(starts) > 1:
                            raise ApiError(409, 'HISTORY_CONFLICT', '本轮已有开始记录。')
                        run.start_time = starts[0].watch_time if starts else dto.UNKNOWN
                        run.revision += 1
                        valid_run(run)
            result['record'] = output(row)
            result['run'] = output(session.get(WatchRun, row.run_id)) if row.run_id else None
            if action == 'retract' and row.kind == 'started' and row.run_id:
                run = require(session, WatchRun, row.run_id)
                if result['local_result'] != 'unchanged':
                    run.start_time = dto.UNKNOWN
                    run.revision += 1
                result['run'] = output(run)
        elif action == 'undo_episode':
            owned_run(session, work_id, value.run_id)
            rows = list(session.scalars(select(WatchRecord).where(WatchRecord.work_id == work_id,
                WatchRecord.run_id == value.run_id, WatchRecord.episode_id == value.episode_id,
                WatchRecord.kind == 'episode_completed', WatchRecord.retracted.is_(False)).order_by(WatchRecord.id)))
            if [dict(id=row.id, revision=row.revision) for row in rows] != payload['records']:
                raise ApiError(409, 'REVISION_CONFLICT', '这集的记录已改变，请刷新后重新确认撤销。')
            for row in rows:
                row.retracted, row.revision = True, row.revision + 1
            anchor = session.scalar(select(ResumePoint).where(ResumePoint.work_id == work_id,
                ResumePoint.run_id == value.run_id, ResumePoint.episode_id == value.episode_id))
            if anchor and anchor.position_seconds is None:
                # Keep the stable anchor identity used by old mutation receipts.
                # An undone episode resumes at its beginning, rather than claiming completion.
                anchor.position_seconds, anchor.revision, anchor.updated_at = 0, anchor.revision + 1, utc_now()
                result['resume_point'] = output(anchor)
            result['local_result'] = 'saved' if rows or result['resume_point'] else 'unchanged'
        elif action == 'resume':
            run = owned_run(session, work_id, value.run_id)
            owned_episode(session, work_id, value.episode_id)
            row = session.scalar(select(ResumePoint).where(ResumePoint.work_id == work_id, ResumePoint.run_id == value.run_id))
            revision(row, value.expected_revision)
            if value.complete_through:
                snapshot = require(session, EpisodeSnapshot, work_id)
                revision(snapshot, value.expected_episode_revision)
                target_episode = next((ep for ep in snapshot.items if ep['episode_id'] == value.episode_id), None)
                if target_episode is None:
                    raise ApiError(422, 'EPISODE_MISMATCH', '目标章节不在当前完整章节快照中。')
                # Use the complete snapshot, including fractions and chapters off-screen.
                # Special chapters belong to their own sequence, never the regular one.
                episode_ids = sorted(ep['episode_id'] for ep in snapshot.items
                    if ep['episode_type'] == target_episode['episode_type'] and ep['sort'] <= target_episode['sort'])
                existing_records = list(session.scalars(select(WatchRecord).where(
                    WatchRecord.work_id == work_id, WatchRecord.run_id == value.run_id,
                    WatchRecord.kind == 'episode_completed', WatchRecord.retracted.is_(False))
                    .order_by(WatchRecord.recorded_at, WatchRecord.id)))
                records_by_episode = {}
                for record in existing_records:
                    records_by_episode.setdefault(record.episode_id, []).append(record)
                completion_time = payload.get('watch_time', dto.UNKNOWN)
                for episode_id in episode_ids:
                    records = records_by_episode.get(episode_id, [])
                    if not records:
                        new_record(session, work_id, 'episode_completed', completion_time, value.run_id, episode_id)
                    elif (completion_time['precision'] != 'unknown'
                            and all(record.watch_time['precision'] == 'unknown' for record in records)):
                        # Fill one undated fact in this context without duplicating
                        # it or overwriting an existing known viewing time.
                        set_time(records[0], completion_time)
                        records[0].revision += 1
                if value.sync_episode:
                    remote_payload = dict(episode_ids=episode_ids, status='completed',
                        expected_episode_revision=value.expected_episode_revision)
                    if 'watch_time' in payload:
                        remote_payload['completion_watch_time'] = payload['watch_time']
                    intent = collections.watching.create_intent(session, work_id, 'episode_write',
                        remote_payload, key, digest, run=run, local='saved', intent_id=remote_claim)
                    intent.episode_results = [dict(episode_id=ep, state='uncertain', error_code=None) for ep in episode_ids]
                    result['remote_operation_id'] = intent.id
            if row is None:
                row = ResumePoint(id=str(uuid4()), work_id=work_id, run_id=value.run_id, revision=1)
                session.add(row)
                status = 201
            else:
                row.revision += 1
            row.episode_id, row.position_seconds, row.updated_at = value.episode_id, value.position_seconds, utc_now()
            row.source = 'manual'
            result['resume_point'] = output(row)
        elif action == 'patch_run':
            row = require(session, WatchRun, target)
            if row.state == 'draft':
                raise ApiError(409, 'HISTORY_CONFLICT', '待确认轮次不能由修正接口激活。')
            revision(row, value.expected_revision)
            if row.state != 'ended' and (payload.get('result') is not None or 'end_time' in payload):
                raise ApiError(422, 'HISTORY_CONFLICT', '仅已结束轮次可修正结束信息。')
            for field in ('start_time', 'end_time', 'result'):
                if field in payload:
                    setattr(row, field, payload[field])
            row.revision += 1
            valid_run(row)
            if 'start_time' in payload:
                starts = list(session.scalars(select(WatchRecord).where(WatchRecord.run_id == row.id,
                    WatchRecord.kind == 'started', WatchRecord.retracted.is_(False))))
                if not starts:
                    new_record(session, work_id, 'started', row.start_time, row.id)
                else:
                    for record in starts:
                        set_time(record, row.start_time)
                        record.revision += 1
            terminals = terminal_records(session, row.id)
            desired = {'completed': 'work_completed', 'abandoned': 'abandoned'}.get(row.result)
            matching = None
            for record in terminals:
                if record.kind == desired:
                    matching = record
                    set_time(record, row.end_time)
                else:
                    record.retracted = True
                record.revision += 1
            # Flush suppression before creating the replacement unique basis.
            session.flush()
            if desired and matching is None:
                new_record(session, work_id, desired, row.end_time, row.id)
            result['run'] = output(row)
        else:
            raise ValueError('Unknown history mutation')
        session.flush()
        result = dto.MutationResult.model_validate(result).model_dump(mode='json')
        session.add(HistoryMutation(request_key=key, work_id=work_id, payload_hash=digest,
            result_http_status=status, result_body=result))
        session.commit()
        return status, result


def reconcile_run(session, work_id, status):
    """External status changes update lifecycle, never manufacture dated facts."""
    run = session.scalar(select(WatchRun).where(WatchRun.work_id == work_id, WatchRun.state.in_(['active', 'paused'])))
    if run is None:
        return
    before = run.state, run.result
    if status == 'watching':
        run.state = 'active'
    elif status in {'wish', 'on_hold', 'dropped'}:
        run.state = 'paused'
    else:
        run.state, run.result, run.end_time = 'ended', 'unknown', dto.UNKNOWN
    if before != (run.state, run.result):
        run.revision += 1
        run.state_reason = 'external_state'


def watching(session, work_id, limit, offset):
    require(session, Work, work_id)
    baseline = session.scalar(select(WatchBaseline).where(WatchBaseline.work_id == work_id))
    all_runs = select(WatchRun).where(WatchRun.work_id == work_id, WatchRun.state != 'draft')
    current = session.scalar(all_runs.where(WatchRun.state.in_(['active', 'paused'])))
    snapshot = session.get(CollectionSnapshot, work_id)
    # A stale or absent collection must never present an active current run.
    if current and current.state == 'active' and not (snapshot and snapshot.present and snapshot.status == 'watching'):
        current = None
    anchor = session.scalar(select(ResumePoint).where(ResumePoint.work_id == work_id,
        ResumePoint.run_id == (current.id if current else None)))
    last = session.scalar(all_runs.order_by(WatchRun.created_at.desc(), WatchRun.id.desc()).limit(1))
    progress = session.execute(select(WatchRecord.run_id, func.count(func.distinct(WatchRecord.episode_id)))
        .where(WatchRecord.work_id == work_id, WatchRecord.retracted.is_(False),
               WatchRecord.kind == 'episode_completed', WatchRecord.run_id.is_not(None))
        .group_by(WatchRecord.run_id)).all()
    return dict(run_progress=[dict(run_id=key, completed_episode_count=count) for key, count in progress], episodes=[dto.EpisodeIdentity.model_validate({key: getattr(ep, key) for key in dto.EpisodeIdentity.model_fields}).model_dump(mode='json')
        for ep in session.scalars(select(WatchEpisode).where(WatchEpisode.work_id == work_id).order_by(WatchEpisode.episode_type, WatchEpisode.sort, WatchEpisode.episode_id))],
        baseline=output(baseline), runs=[output(row) for row in session.scalars(
        all_runs.order_by(WatchRun.created_at.desc(), WatchRun.id.desc()).limit(limit).offset(offset))],
        current_run=output(current), resume_point=output(anchor),
        hint=(snapshot.history_hint if snapshot and snapshot.history_hint and current is None else
              'external_state' if last and last.state_reason == 'external_state' else
              'rewatch_or_state_correction' if snapshot and snapshot.status == 'watching' and current is None
              and baseline is not None else None),
        total=session.scalar(select(func.count()).select_from(all_runs.subquery())), limit=limit, offset=offset)


def viewings(session, work_id, limit, offset):
    """One locally recorded viewing, whether begun here or backfilled as finished.

    This read model leaves original facts, request receipts and associations intact.
    Baselines, isolated episodes and draft remote intents never add a viewing.
    """
    # Keep numbering, page rows and totals on the same SQLite read snapshot.
    session.execute(text('BEGIN'))
    require(session, Work, work_id)
    dated_runs = select(WatchRecord.run_id, func.min(WatchRecord.time_lower).label('first_time')).where(
        WatchRecord.work_id == work_id, WatchRecord.retracted.is_(False), WatchRecord.run_id.is_not(None),
        WatchRecord.kind.in_(['started', 'work_completed'])
    ).group_by(WatchRecord.run_id).subquery()
    bases = union_all(
        select(WatchRun.id, literal('run').label('kind'), WatchRun.created_at.label('entered_at'),
               func.coalesce(dated_runs.c.first_time, func.unixepoch(WatchRun.created_at)).label('order_time')
        ).outerjoin(dated_runs, dated_runs.c.run_id == WatchRun.id).where(
            WatchRun.work_id == work_id, WatchRun.state != 'draft'),
        select(WatchRecord.id, literal('completion').label('kind'), WatchRecord.recorded_at.label('entered_at'),
               func.coalesce(WatchRecord.time_lower, func.unixepoch(WatchRecord.recorded_at)).label('order_time')).where(
            WatchRecord.work_id == work_id, WatchRecord.run_id.is_(None),
            WatchRecord.kind == 'work_completed', WatchRecord.retracted.is_(False))).subquery()
    numbered = select(bases, func.row_number().over(order_by=(bases.c.order_time, bases.c.entered_at, bases.c.id)).label('number')).subquery()
    rows = session.execute(select(numbered).order_by(numbered.c.number.desc()).limit(limit).offset(offset)).mappings().all()
    runs = {row.id: output(row) for row in session.scalars(select(WatchRun).where(
        WatchRun.id.in_([row['id'] for row in rows if row['kind'] == 'run'])))}
    completions = {row.id: output(row) for row in session.scalars(select(WatchRecord).where(
        WatchRecord.id.in_([row['id'] for row in rows if row['kind'] == 'completion'])))}
    return dict(items=[dict(number=row['number'], run=runs.get(row['id']), completion=completions.get(row['id'])) for row in rows],
        total=session.scalar(select(func.count()).select_from(bases)), limit=limit, offset=offset,
        loose_episode_count=session.scalar(select(func.count()).select_from(WatchRecord).where(
            WatchRecord.work_id == work_id, WatchRecord.run_id.is_(None),
            WatchRecord.kind == 'episode_completed', WatchRecord.retracted.is_(False))))


def timeline(session, *, work_id=None, run_id=None, time_group='known', from_date=None, to_date=None,
             timezone='UTC', limit=24, offset=0, standalone=False, episodes_only=False):
    if standalone and run_id:
        raise ApiError(422, 'VALIDATION_ERROR', '独立记录不能同时筛选观看轮次。')
    if work_id:
        require(session, Work, work_id)
    if run_id:
        run = require(session, WatchRun, run_id)
        owned_run(session, work_id or run.work_id, run_id)
    if time_group == 'unknown' and (from_date or to_date) or from_date and to_date and from_date > to_date:
        raise ApiError(422, 'VALIDATION_ERROR', '未知日期不能混用日期筛选，起止日期须有序。')
    zone = ZoneInfo(timezone)
    queries = []
    for model, kind in ((WatchRecord, 'record'), (WatchBaseline, 'baseline')):
        query = select(literal(kind).label('item_type'), model.id, model.work_id,
                       model.time_lower, model.time_upper, model.date_lower, model.date_upper)
        if model is WatchRecord:
            query = query.where(model.retracted.is_(False))
            if episodes_only:
                query = query.where(model.kind == 'episode_completed')
            if standalone:
                query = query.where(model.run_id.is_(None))
            if run_id:
                query = query.where(model.run_id == run_id)
        elif run_id or standalone or episodes_only:
            continue
        if work_id:
            query = query.where(model.work_id == work_id)
        queries.append(query)
    all_items = union_all(*queries).subquery()
    unknown = all_items.c.time_lower.is_(None)
    unknown_total = session.scalar(select(func.count()).select_from(all_items).where(unknown))
    conditions = [unknown if time_group == 'unknown' else ~unknown]
    for boundary, value in (('from', from_date), ('to', to_date)):
        if value is None:
            continue
        stamp = datetime.combine(date.fromisoformat(value), time.min if boundary == 'from' else time.max, zone).timestamp()
        if boundary == 'from':
            conditions.append(or_(all_items.c.date_upper >= value,
                and_(all_items.c.date_upper.is_(None), all_items.c.time_upper >= stamp)))
        else:
            conditions.append(or_(all_items.c.date_lower <= value,
                and_(all_items.c.date_lower.is_(None), all_items.c.time_lower <= stamp)))
    filtered = select(all_items).where(*conditions)
    total = session.scalar(select(func.count()).select_from(filtered.subquery()))
    rows = session.execute(filtered.order_by(all_items.c.time_upper.desc(), all_items.c.time_lower.desc(),
        all_items.c.id.desc()).limit(limit).offset(offset)).mappings().all()
    work_ids = {row['work_id'] for row in rows}
    works = {row.id: {key: getattr(row, key) for key in dto.WorkSummary.model_fields}
             for row in session.scalars(select(Work).where(Work.id.in_(work_ids)))}
    items = []
    # Batch rows by kind instead of a query per timeline item.
    for model, kind in ((WatchRecord, 'record'), (WatchBaseline, 'baseline')):
        ids = [row['id'] for row in rows if row['item_type'] == kind]
        items.extend(dict(output(row), item_type=kind, work=works[row.work_id])
                     for row in session.scalars(select(model).where(model.id.in_(ids))))
    episode_ids = {item['episode_id'] for item in items if item['item_type'] == 'record' and item['episode_id'] is not None}
    episodes = {ep.episode_id: dto.EpisodeIdentity.model_validate({key: getattr(ep, key) for key in dto.EpisodeIdentity.model_fields}).model_dump(mode='json')
        for ep in session.scalars(select(WatchEpisode).where(WatchEpisode.episode_id.in_(episode_ids)))}
    for item in items:
        if item['item_type'] == 'record':
            item['episode'] = episodes.get(item['episode_id'])
    positions = {row['id']: index for index, row in enumerate(rows)}
    items.sort(key=lambda row: positions[row['id']])
    return dict(items=items, total=total, limit=limit, offset=offset, unknown_total=unknown_total)


def calendar_days(session, from_date, to_date, timezone):
    """Day precision only: coarse dates never invent activity on a specific day."""
    start, end = date.fromisoformat(from_date), date.fromisoformat(to_date)
    if start > end or (end - start).days > 365:
        raise ApiError(422, 'VALIDATION_ERROR', '日历范围须有序且不超过 366 天。')
    zone = ZoneInfo(timezone)
    low = datetime.combine(start, time.min, zone).timestamp()
    high = datetime.combine(end, time.max, zone).timestamp()
    rows = []
    for model in (WatchRecord, WatchBaseline):
        query = select(model.work_id, model.watch_time).where(or_(
            and_(model.date_lower >= from_date, model.date_upper <= to_date),
            and_(model.date_lower.is_(None), model.time_upper >= low, model.time_lower <= high)))
        if model is WatchRecord:
            query = query.where(model.retracted.is_(False))
        rows.extend(session.execute(query).all())
    grouped = {}
    for work_id, value in rows:
        if value['precision'] == 'exact':
            day = datetime.fromisoformat(value['value']).astimezone(zone).date().isoformat()
        elif value['precision'] == 'day':
            day = value['value']
        else:
            continue
        if from_date <= day <= to_date:
            group = grouped.setdefault(day, dict(records=0, works=set()))
            group['records'] += 1
            group['works'].add(work_id)
    return dict(from_date=from_date, to_date=to_date, timezone=timezone, days=[
        dict(date=day, record_count=value['records'], work_count=len(value['works']))
        for day, value in sorted(grouped.items())])
