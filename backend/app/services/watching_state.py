"""Item-state transitions own viewing rounds; episode facts never do."""
from uuid import uuid4

from sqlalchemy import select

from app.api.errors import ApiError
from app.api import history_schemas as dto
from app.db.models import WatchBaseline, WatchIntent, WatchRecord, WatchRun
from app.services import history
from app.services.resources import utc_now


def prepare(session, work_id, status, snapshot):
    stamp = utc_now()
    watch_time = dict(precision='exact', value=stamp, timezone='UTC')
    run = session.scalar(select(WatchRun).where(WatchRun.work_id == work_id,
        WatchRun.state.in_(['active', 'paused'])))
    if status == 'completed' and snapshot.status != status and run is None:
        # A local backfill may already have completed the round owned by the
        # last confirmed item state. Reuse it only while that state revision is current.
        prior = session.scalar(select(WatchIntent).where(WatchIntent.work_id == work_id,
            WatchIntent.kind == 'watch_action', WatchIntent.run_id.is_not(None),
            WatchIntent.result_http_status == 200).order_by(WatchIntent.created_at.desc(), WatchIntent.id.desc()).limit(1))
        if prior:
            body = prior.result_body or {}
            collection = body.get('work', {}).get('collection') or body.get('collection', {})
            candidate = session.get(WatchRun, prior.run_id)
            if (collection.get('status') == snapshot.status and collection.get('revision') == snapshot.revision
                    and candidate.result == 'completed' and history.terminal_records(session, candidate.id)):
                run = candidate
    if status == 'watching' and snapshot.status != status and run is None:
        # Old explicit abandon/external-state closures can resume an unfinished round.
        last = session.scalar(select(WatchRun).where(WatchRun.work_id == work_id,
            WatchRun.state != 'draft').order_by(WatchRun.created_at.desc(), WatchRun.id.desc()).limit(1))
        if snapshot.status in {'wish', 'on_hold', 'dropped'} and last and last.result != 'completed':
            run = last
        else:
            run = WatchRun(id=str(uuid4()), work_id=work_id, state='draft', result=None,
                start_time=watch_time, end_time=dto.UNKNOWN, revision=1, created_at=stamp, state_reason='explicit')
            session.add(run)
    return dto.StateInput(action='set_state', status=status, expected_collection_revision=snapshot.revision,
        watch_time=watch_time).model_dump(mode='json'), run


def apply(session, intent):
    """Called exactly once, in the transaction publishing a confirmed item state."""
    status = intent.payload['status']
    if status == intent.remote_before:
        intent.local_result = 'unchanged'
        return
    run = session.get(WatchRun, intent.run_id) if intent.run_id else None
    terminals = history.terminal_records(session, run.id) if run else []
    completed = next((row for row in terminals if row.kind == 'work_completed'), None)
    if status == 'watching':
        if run is None or completed:
            raise ApiError(409, 'HISTORY_CONFLICT', '观看轮次已改变，状态已确认；请刷新核对本地历程。')
        if session.scalar(select(WatchRun.id).where(WatchRun.work_id == intent.work_id,
                WatchRun.state.in_(['active', 'paused']), WatchRun.id != run.id)):
            raise ApiError(409, 'HISTORY_CONFLICT', '已有另一轮观看，请刷新核对。')
        if run.state == 'draft':
            if intent.remote_before == 'completed' and not session.scalar(select(WatchBaseline.id).where(
                    WatchBaseline.work_id == intent.work_id)) and not session.scalar(select(WatchRecord.id).where(
                    WatchRecord.work_id == intent.work_id, WatchRecord.kind == 'work_completed', WatchRecord.retracted.is_(False))):
                baseline = WatchBaseline(id=str(uuid4()), work_id=intent.work_id, revision=1,
                    source={'kind': 'bangumi_baseline', 'import_id': None})
                history.set_time(baseline, dto.UNKNOWN)
                session.add(baseline)
            record = history.new_record(session, intent.work_id, 'started', run.start_time, run.id)
            session.flush()
            intent.record_id = record.id
        else:
            for terminal in terminals:
                terminal.retracted, terminal.revision = True, terminal.revision + 1
        run.state, run.result, run.end_time = 'active', None, dto.UNKNOWN
    elif status == 'completed':
        if completed:
            intent.record_id = completed.id
            intent.local_result = 'unchanged'
            return
        for terminal in terminals:
            terminal.retracted, terminal.revision = True, terminal.revision + 1
        session.flush()
        observations = list(session.scalars(select(WatchRecord).where(WatchRecord.work_id == intent.work_id,
            WatchRecord.run_id == run.id, WatchRecord.kind == 'work_completed', WatchRecord.retracted.is_(False),
            WatchRecord.source['work_completion_confirmed'].as_boolean().is_(False)))) if run else []
        if len(observations) == 1:
            record = observations[0]
            record.source = {key: value for key, value in record.source.items() if key != 'work_completion_confirmed'}
            record.revision += 1
        else:
            record = history.new_record(session, intent.work_id, 'work_completed',
                intent.payload['watch_time'], run.id if run else None)
        session.flush()
        intent.record_id = record.id
        if run:
            run.state, run.result, run.end_time = 'ended', 'completed', record.watch_time
    elif run:
        if completed:
            intent.local_result = 'unchanged'
            return
        # Wish/on-hold/dropped are item states, never a completed round.
        run.state, run.result, run.end_time = 'paused', None, dto.UNKNOWN
    if run:
        run.state_reason, run.revision = 'explicit', run.revision + 1
        history.valid_run(run)
    intent.local_result = 'saved' if run or intent.record_id else 'unchanged'
