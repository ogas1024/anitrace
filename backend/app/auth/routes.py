from dataclasses import replace
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete

from app.api.dependencies import get_session
from app.api.errors import ApiError, ErrorResponse
from app.auth.dependencies import require_browser_session, validate_session
from app.auth.service import (COOKIE_NAME, PASSWORD_HASHER, SESSION_SECONDS, create_session, csrf_token,
                              reject_auth_mixture, reject_origin, token_hash, verify_login)
from app.private_settings import write_override
from app.db.models import LoginSession

router = APIRouter(prefix="/api/v1/auth", responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 422, 429, 503)})


class LoginInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=1024)


class SessionResult(BaseModel):
    authenticated: Literal[True] = True
    csrf_token: str


@router.post("/login", response_model=SessionResult, operation_id="login")
def login(value: LoginInput, request: Request, response: Response, session=Depends(get_session)):
    reject_auth_mixture(request)
    if request.headers.get("authorization"):
        raise ApiError(401, "AUTH_REQUIRED", "登录接口不接受 Bearer。")
    reject_origin(request)
    with request.app.state.settings_lock:
        verify_login(request, value.username, value.password)
        # Rotate this browser's previous session after successful authentication.
        old = request.cookies.get(COOKIE_NAME)
        if old:
            session.execute(delete(LoginSession).where(LoginSession.token_hash == token_hash(old)))
            session.commit()
        raw, csrf = create_session(request)
    response.set_cookie(COOKIE_NAME, raw, max_age=SESSION_SECONDS, httponly=True,
                        secure=request.app.state.settings.secure_cookie, samesite="lax", path="/")
    return SessionResult(csrf_token=csrf)


@router.get("/session", response_model=SessionResult, operation_id="getSession")
def get_current_session(raw: Annotated[str, Depends(require_browser_session)]):
    return SessionResult(csrf_token=csrf_token(raw))


@router.post("/logout", status_code=204, operation_id="logout", response_class=Response)
def logout(raw: Annotated[str, Depends(require_browser_session)], request: Request):
    with request.app.state.database.sessions() as session:
        session.execute(delete(LoginSession).where(LoginSession.token_hash == token_hash(raw)))
        session.commit()
    response = Response(status_code=204)
    response.delete_cookie(COOKIE_NAME, httponly=True, secure=request.app.state.settings.secure_cookie,
                           samesite="lax", path="/")
    return response

class AccountUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    current_password: str = Field(min_length=1, max_length=1024)
    new_username: str | None = Field(default=None, min_length=1, max_length=100)
    new_password: str | None = Field(default=None, min_length=12, max_length=1024)


@router.put("/account", status_code=204, operation_id="updateAccount", response_class=Response)
def update_account(value: AccountUpdate, raw: Annotated[str, Depends(require_browser_session)],
                   request: Request, session=Depends(get_session)):
    with request.app.state.settings_lock:
        validate_session(request, raw)
        settings = request.app.state.settings
        username = value.new_username if value.new_username is not None else settings.admin_username
        if username.strip() != username or any(ord(c) < 32 for c in username):
            raise ApiError(422, "INVALID_USERNAME", "请移除用户名首尾空白和控制字符。")
        try:
            verify_login(request, settings.admin_username, value.current_password)
        except ApiError as error:
            if error.code == "INVALID_CREDENTIALS":
                raise ApiError(403, error.code, "当前密码不正确。") from None
            raise
        if username == settings.admin_username and value.new_password in (None, value.current_password):
            raise ApiError(422, "NO_CHANGE", "请输入不同的新用户名或新密码。")
        encoded = PASSWORD_HASHER.hash(value.new_password) if value.new_password else settings.password_hash
        # Stage revocation first. Roll back on file failure. Credential-version
        # checks also invalidate prior sessions if interrupted after the rename.
        session.execute(delete(LoginSession))
        write_override(settings.data_dir / "account.json", {"username": username, "password_hash": encoded})
        request.app.state.settings = replace(settings, admin_username=username, password_hash=encoded)
        session.commit()
    response = Response(status_code=204)
    response.delete_cookie(COOKIE_NAME, httponly=True, secure=settings.secure_cookie, samesite="lax", path="/")
    return response
