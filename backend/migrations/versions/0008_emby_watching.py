"""Explicit Emby mappings, normalized evidence and opt-in collection settings."""
from alembic import op
import sqlalchemy as sa

revision = '0008_emby_watching'
down_revision = '0007_history_imports'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('resume_points', sa.Column('source', sa.String(16), nullable=False, server_default='manual'))
    op.drop_index('uq_watch_records_completion', table_name='watch_records')
    op.create_index('uq_watch_records_completion', 'watch_records', ['run_id'], unique=True,
        sqlite_where=sa.text("kind = 'work_completed' AND retracted = 0 AND run_id IS NOT NULL AND COALESCE(json_extract(source, '$.work_completion_confirmed'), 1) = 1"))
    op.execute("""CREATE TABLE emby_watch_mappings (
	id VARCHAR(36) NOT NULL,
	work_id VARCHAR(36) NOT NULL,
	server_id VARCHAR(200) NOT NULL,
	user_id VARCHAR(200) NOT NULL,
	item_id VARCHAR(200) NOT NULL,
	binding_signature VARCHAR(64) NOT NULL,
	episode_ids JSON NOT NULL,
	item_name TEXT NOT NULL,
	revision INTEGER NOT NULL,
	active BOOLEAN NOT NULL,
	confirmed_at VARCHAR(40) NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (server_id, user_id, item_id, work_id),
	CHECK (revision >= 1),
	FOREIGN KEY(work_id) REFERENCES works (id)
)""")
    op.execute("""CREATE INDEX ix_emby_watch_mappings_work_id ON emby_watch_mappings (work_id)""")
    op.execute("""CREATE UNIQUE INDEX uq_emby_watch_mapping_active ON emby_watch_mappings (server_id, user_id, item_id) WHERE active = 1""")
    op.execute("""CREATE TABLE emby_watch_evidence (
	id VARCHAR(36) NOT NULL,
	dedupe_key VARCHAR(64) NOT NULL,
	server_id VARCHAR(200) NOT NULL,
	user_id VARCHAR(200) NOT NULL,
	item_id VARCHAR(200) NOT NULL,
	session_id VARCHAR(200),
	work_id VARCHAR(36),
	mapping_id VARCHAR(36),
	mapping_revision INTEGER,
	episode_ids JSON NOT NULL,
	source VARCHAR(16) NOT NULL,
	event VARCHAR(24) NOT NULL,
	occurred_at VARCHAR(40),
	received_at VARCHAR(40) NOT NULL,
	position_ticks INTEGER,
	runtime_ticks INTEGER,
	paused BOOLEAN NOT NULL,
	state VARCHAR(16) NOT NULL,
	reason VARCHAR(64) NOT NULL,
	record_ids JSON NOT NULL,
	revision INTEGER NOT NULL,
	remote_operation_id VARCHAR(36),
	remote_error VARCHAR(64),
	PRIMARY KEY (id),
	CHECK (revision >= 1),
	CHECK (state IN ('queued','pending','recorded','ignored')),
	UNIQUE (dedupe_key),
	FOREIGN KEY(work_id) REFERENCES works (id),
	FOREIGN KEY(mapping_id) REFERENCES emby_watch_mappings (id)
)""")
    op.execute("""CREATE INDEX ix_emby_watch_evidence_session ON emby_watch_evidence (server_id, user_id, item_id, session_id)""")
    op.execute("""CREATE INDEX ix_emby_watch_evidence_work_id ON emby_watch_evidence (work_id)""")
    op.execute("""CREATE TABLE emby_watch_preferences (
	id INTEGER NOT NULL,
	enabled BOOLEAN NOT NULL,
	auto_record BOOLEAN NOT NULL,
	sync_episodes BOOLEAN NOT NULL,
	revision INTEGER NOT NULL,
	context_hash VARCHAR(64) NOT NULL,
	PRIMARY KEY (id)
)""")
    op.execute("""CREATE TABLE emby_watch_previews (
	id VARCHAR(36) NOT NULL,
	context_hash VARCHAR(64) NOT NULL,
	expires_at VARCHAR(40) NOT NULL,
	items JSON NOT NULL,
	applied_at VARCHAR(40),
	result_body JSON,
	PRIMARY KEY (id)
)""")
    op.execute("""CREATE TABLE emby_watch_requests (
        request_key VARCHAR(36) NOT NULL PRIMARY KEY,
        preview_id VARCHAR(36) NOT NULL,
        result_body JSON NOT NULL,
        created_at VARCHAR(40) NOT NULL
    )""")


def downgrade():
    bind = op.get_bind()
    if any(bind.execute(sa.text(f'SELECT 1 FROM {name} LIMIT 1')).first()
           for name in ('emby_watch_mappings', 'emby_watch_evidence', 'emby_watch_requests')):
        raise ValueError('Emby evidence exists; restore the pre-upgrade backup with its matching application.')
    for name in ('emby_watch_requests', 'emby_watch_previews', 'emby_watch_preferences', 'emby_watch_evidence', 'emby_watch_mappings'):
        op.drop_table(name)
    op.drop_column('resume_points', 'source')
    op.drop_index('uq_watch_records_completion', table_name='watch_records')
    op.create_index('uq_watch_records_completion', 'watch_records', ['run_id'], unique=True,
        sqlite_where=sa.text("kind = 'work_completed' AND retracted = 0 AND run_id IS NOT NULL"))
