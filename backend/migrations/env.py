from alembic import context

from app.db.models import Base
from app.db.session import create_sqlite_engine

engine = create_sqlite_engine(context.config.attributes["database_path"])
try:
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata,
                          render_as_batch=True)
        with context.begin_transaction():
            context.run_migrations()
finally:
    engine.dispose()
