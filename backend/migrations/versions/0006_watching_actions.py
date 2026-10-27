"""Durable watching intentions and disposable full chapter snapshots."""
from alembic import op
import sqlalchemy as sa

revision = '0006_watching_actions'
down_revision = '0005_watch_history'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('collection_snapshots', sa.Column('history_hint', sa.String(40)))
    op.add_column('provider_state', sa.Column('episode_writes_blocked', sa.Boolean(), nullable=False, server_default='0'))
    # Rebuild the constrained operation shape, retaining every existing column/row.
    op.drop_index('ix_operations_state', table_name='operations')
    op.rename_table('operations', 'operations_h02_legacy')
    create_operations()
    op.execute('INSERT INTO operations SELECT * FROM operations_h02_legacy')
    op.drop_table('operations_h02_legacy')
    op.create_index('ix_operations_state', 'operations', ['state'])
    op.create_table('episode_snapshots',
        sa.Column('work_id', sa.String(36), sa.ForeignKey('works.id'), primary_key=True),
        sa.Column('revision', sa.Integer(), nullable=False), sa.Column('items', sa.JSON(), nullable=False),
        sa.Column('checked_at', sa.String(40), nullable=False), sa.Column('collected', sa.Boolean(), nullable=False),
        sa.Column('refresh_error', sa.String(64)), sa.Column('config_fingerprint', sa.String(64), nullable=False),
        sa.CheckConstraint('revision >= 1'))
    op.create_table('watch_intents',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('work_id', sa.String(36), sa.ForeignKey('works.id'), nullable=False),
        sa.Column('request_key', sa.String(36), unique=True, nullable=False),
        sa.Column('payload_hash', sa.String(64), nullable=False), sa.Column('kind', sa.String(24), nullable=False),
        sa.Column('payload', sa.JSON(), nullable=False), sa.Column('run_id', sa.String(36)),
        sa.Column('record_id', sa.String(36), sa.ForeignKey('watch_records.id')),
        sa.Column('local_result', sa.String(16), nullable=False), sa.Column('created_at', sa.String(40), nullable=False),
        sa.Column('remote_before', sa.String(16)), sa.Column('episode_results', sa.JSON(), nullable=False),
        sa.Column('result_http_status', sa.Integer()), sa.Column('result_body', sa.JSON()),
        sa.Column('episode_side_effect', sa.Boolean(), nullable=False, server_default='0'),
        sa.ForeignKeyConstraint(['run_id', 'work_id'], ['watch_runs.id', 'watch_runs.work_id']),
        sa.CheckConstraint("kind IN ('watch_action','episode_write')"),
        sa.CheckConstraint("local_result IN ('saved','unchanged','pending')"))
    op.create_index('ix_watch_intents_work_id', 'watch_intents', ['work_id'])



def create_operations(legacy=False):
    shape = (
        sa.CheckConstraint("(kind = 'collection_write' AND request_key IS NOT NULL AND work_id IS NOT NULL "
            "AND target_status IS NOT NULL AND target_status IN ('wish','watching','completed','on_hold','dropped') "
            "AND expected_revision IS NOT NULL AND expected_revision >= 0 AND payload_hash IS NOT NULL) OR "
            "(kind != 'collection_write' AND request_key IS NULL AND work_id IS NULL AND target_status IS NULL "
            "AND expected_revision IS NULL AND payload_hash IS NULL)"),
    ) if legacy else (
        sa.CheckConstraint("(kind = 'collection_write' AND request_key IS NOT NULL AND work_id IS NOT NULL "
            "AND target_status IS NOT NULL AND target_status IN ('wish','watching','completed','on_hold','dropped') "
            "AND expected_revision IS NOT NULL AND expected_revision >= 0 AND payload_hash IS NOT NULL) OR "
            "(kind IN ('watch_action','episode_write') AND request_key IS NOT NULL AND work_id IS NOT NULL "
            "AND expected_revision IS NOT NULL AND expected_revision >= 0 AND payload_hash IS NOT NULL "
            "AND ((kind = 'watch_action' AND target_status IS NOT NULL AND target_status IN ('watching','completed','on_hold','dropped')) "
            "OR (kind = 'episode_write' AND target_status IS NULL))) OR "
            "(kind IN ('bangumi_sync','emby_sync') AND request_key IS NULL AND work_id IS NULL AND target_status IS NULL "
            "AND expected_revision IS NULL AND payload_hash IS NULL)"),
    )
    op.create_table('operations',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('kind', sa.String(24), nullable=False), sa.Column('state', sa.String(16), nullable=False),
        sa.Column('request_key', sa.String(36), unique=True),
        sa.Column('work_id', sa.String(36), sa.ForeignKey('works.id')),
        sa.Column('target_status', sa.String(16)), sa.Column('expected_revision', sa.Integer()),
        sa.Column('payload_hash', sa.String(64)), sa.Column('created_at', sa.String(40), nullable=False),
        sa.Column('finished_at', sa.String(40)), sa.Column('error_code', sa.String(64)),
        sa.Column('error_message', sa.Text()), sa.Column('result_http_status', sa.Integer()),
        sa.Column('result_body', sa.JSON()),
        sa.CheckConstraint("kind IN ('collection_write','bangumi_sync','emby_sync')" if legacy else "kind IN ('collection_write','watch_action','episode_write','bangumi_sync','emby_sync')"),
        sa.CheckConstraint("state IN ('queued','running','succeeded','failed','uncertain')"),
        *shape,
        sa.CheckConstraint("(state IN ('queued','running','uncertain') AND finished_at IS NULL) OR "
            "(state IN ('succeeded','failed') AND finished_at IS NOT NULL)"))


def downgrade():
    connection = op.get_bind()
    if connection.execute(sa.text("SELECT 1 FROM watch_intents LIMIT 1")).first() or connection.execute(
            sa.text("SELECT 1 FROM operations WHERE kind IN ('watch_action','episode_write') LIMIT 1")).first():
        raise ValueError('Watching intentions exist; restore the pre-upgrade backup with its matching application.')
    op.drop_table('watch_intents')
    op.drop_table('episode_snapshots')
    op.drop_index('ix_operations_state', table_name='operations')
    op.rename_table('operations', 'operations_h02_legacy')
    create_operations(legacy=True)
    op.execute('INSERT INTO operations SELECT * FROM operations_h02_legacy')
    op.drop_table('operations_h02_legacy')
    op.create_index('ix_operations_state', 'operations', ['state'])
    op.drop_column('provider_state', 'episode_writes_blocked')
    op.drop_column('collection_snapshots', 'history_hint')
