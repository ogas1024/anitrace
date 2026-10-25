from app.api.errors import ApiError


def require_auth() -> None:
    """Fail closed until P0 implements session/CSRF and Agent authentication.

    Only app.demo explicitly overrides this dependency. Do not add an implicit
    development bypass here or enable demo access in a production entrypoint.
    """
    raise ApiError(401, "AUTH_REQUIRED", "请先登录；正式认证尚未实现。")
