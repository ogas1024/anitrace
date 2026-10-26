"""Production image factory; the demo entry point is never imported."""
from pathlib import Path

from app.main import create_app
from app.static import mount_frontend


def create_server():
    app = create_app()
    mount_frontend(app, Path('/app/static'))
    return app
