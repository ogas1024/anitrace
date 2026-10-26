"""Serve the built frontend without masking API errors or arbitrary paths."""
from pathlib import Path

from fastapi import HTTPException, Request
from starlette.responses import FileResponse
from starlette.staticfiles import StaticFiles


class Assets(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if response.status_code == 200:
            response.headers['Cache-Control'] = 'public, max-age=31536000, immutable'
            response.headers['X-Content-Type-Options'] = 'nosniff'
        return response


def mount_frontend(app, root: Path) -> None:
    root = root.resolve()
    if not (root / 'index.html').is_file():
        raise ValueError('前端静态构建缺失。')
    app.mount('/assets', Assets(directory=root / 'assets', check_dir=True), name='assets')

    @app.get('/{path:path}', include_in_schema=False)
    async def frontend(request: Request, path: str):
        if path == 'api' or path.startswith('api/'):
            raise HTTPException(404)
        # Only explicit React routes fall back to index.html.
        parts = path.split('/')
        is_page = (path in {'', 'login', 'settings', 'search', 'history'} or
                   len(parts) == 2 and (parts[0] == 'subjects' or
                   parts[0] == 'library' and parts[1] in {'wish', 'watching', 'completed', 'on_hold', 'dropped'}))
        if is_page:
            return FileResponse(root / 'index.html', headers={'Cache-Control': 'no-cache', 'X-Content-Type-Options': 'nosniff'})
        candidate = (root / path).resolve()
        if not candidate.is_relative_to(root) or not candidate.is_file() or path.startswith('.'):
            raise HTTPException(404)
        return FileResponse(candidate, headers={'X-Content-Type-Options': 'nosniff'})
