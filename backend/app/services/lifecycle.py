"""Local restart recovery only. Never replay an upstream request."""
from sqlalchemy import delete, select

from app.auth.service import credential_version, now_utc, timestamp
from app.config import Settings
from app.db.models import Instance, LoginSession, Operation
from app.db.session import Database


def recover_startup(database: Database, settings: Settings) -> None:
    if not database.is_ready():
        return
    with database.sessions() as session:
        instance = session.get(Instance, 1)
        if instance is None or instance.mode != "production":
            raise ValueError("正式入口拒绝示范数据库；请用 init 创建独立生产库。")
        now = timestamp(now_utc())
        session.execute(delete(LoginSession).where(
            (LoginSession.credential_version != credential_version(settings)) | (LoginSession.expires_at <= now)))
        for operation in session.scalars(select(Operation).where(Operation.state.in_(["queued", "running"]))):
            if operation.kind in {"collection_write", "watch_action", "episode_write"}:
                operation.state = "uncertain"
                operation.error_code = "RESTART_UNCERTAIN"
                operation.error_message = "进程中断，需只读确认结果。"
                operation.result_http_status = None
                operation.result_body = None
            else:
                operation.state = "failed"
                operation.finished_at = now
                operation.error_code = "SYNC_INTERRUPTED"
                operation.error_message = "同步中断，保留上次完整快照。"
                operation.result_http_status = 503
        session.commit()
