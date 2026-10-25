from pathlib import Path

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, event
from sqlalchemy.engine import URL
from sqlalchemy.orm import sessionmaker

BACKEND_ROOT = Path(__file__).resolve().parents[2]


def migration_config(path: Path) -> Config:
    config = Config()
    config.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
    config.attributes["database_path"] = path.resolve()
    return config


def create_sqlite_engine(path: Path):
    engine = create_engine(
        URL.create("sqlite", database=str(path.resolve())),
        connect_args={"check_same_thread": False, "timeout": 5},
    )

    @event.listens_for(engine, "connect")
    def configure_sqlite(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()

    return engine


class Database:
    def __init__(self, path: Path):
        self.path = path.resolve()
        self.engine = create_sqlite_engine(self.path)
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)

    def is_ready(self) -> bool:
        # Reading health must not create a database. Migrations are explicit.
        if not self.path.is_file():
            return False
        with self.engine.connect() as connection:
            current = MigrationContext.configure(connection).get_current_heads()
        expected = ScriptDirectory.from_config(migration_config(self.path)).get_heads()
        return set(current) == set(expected)
