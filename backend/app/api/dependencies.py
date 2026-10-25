from fastapi import Request

from app.api.errors import ApiError


def get_work_reader():
    from app.services.resources import get_work
    return get_work


def get_session(request: Request):
    database = request.app.state.database
    if not database.is_ready():
        raise ApiError(503, "NOT_CONFIGURED", "数据库尚未就绪，请先执行迁移。")
    with database.sessions() as session:
        yield session
