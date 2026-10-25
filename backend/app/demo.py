"""Explicit loopback-only demo entrypoint. Never import this in production."""
from pathlib import Path

from fastapi import Request

from app.api.errors import ApiError
from app.auth.dependencies import require_auth
from app.main import create_app

DEMO_DATABASE = Path(__file__).resolve().parents[1] / "data" / "demo.sqlite3"
DEMO_ORIGINS = {"http://127.0.0.1:5173", "http://127.0.0.1:8000"}


def require_demo_access(request: Request) -> None:
    if (
        request.client is None
        or request.client.host not in {"127.0.0.1", "::1"}
        or request.url.hostname != "127.0.0.1"
        or request.headers.get("x-anitrace-demo") != "1"
        or (request.headers.get("origin") is not None
            and request.headers["origin"] not in DEMO_ORIGINS)
    ):
        raise ApiError(403, "DEMO_LOCAL_ONLY", "此示范仅供本机访问。")


def create_demo_app(database_path: Path = DEMO_DATABASE):
    from app.api.dependencies import get_work_reader
    from app.providers.demo_library import read_demo_work, router
    app = create_app(database_path)
    app.title = "AniTrace local example — not production"
    app.dependency_overrides[require_auth] = require_demo_access
    app.dependency_overrides[get_work_reader] = lambda: read_demo_work
    app.include_router(router)
    return app


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(create_demo_app(), host="127.0.0.1", port=8000, proxy_headers=False)
