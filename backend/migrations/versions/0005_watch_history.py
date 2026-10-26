"""Local watching facts, durable request identities and portable chapter identities."""
from alembic import op
import sqlalchemy as sa

revision = '0005_watch_history'
down_revision = '0004_emby_media'
branch_labels = None
depends_on = None


def time_columns():
    return [sa.Column('time_lower', sa.Float()), sa.Column('time_upper', sa.Float()),
            sa.Column('date_lower', sa.String(10)), sa.Column('date_upper', sa.String(10))]


def resource_checks():
    return (sa.CheckConstraint('source_url IS NULL OR length(source_url) <= 4096', name='ck_resource_url_length'),
            sa.CheckConstraint('length(note) <= 2000', name='ck_resource_note_length'))


def upgrade():
    # Export represents a missing/legacy resource edit time as null, not import time.
    with op.batch_alter_table('resource_notes', table_args=resource_checks()) as batch:
        batch.alter_column('updated_at', existing_type=sa.String(40), nullable=True)
    op.create_table('watch_episodes',
        sa.Column('episode_id', sa.Integer(), primary_key=True),
        sa.Column('work_id', sa.String(36), sa.ForeignKey('works.id'), nullable=False),
        sa.Column('episode_type', sa.Integer(), nullable=False), sa.Column('sort', sa.Float(), nullable=False),
        sa.Column('name', sa.Text(), nullable=False), sa.Column('name_cn', sa.Text(), nullable=False),
        sa.UniqueConstraint('episode_id', 'work_id'),
        sa.CheckConstraint('episode_id > 0 AND episode_type BETWEEN 0 AND 6'))
    op.create_index('ix_watch_episodes_work_id', 'watch_episodes', ['work_id'])
    op.create_table('watch_baselines',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('work_id', sa.String(36), sa.ForeignKey('works.id'), nullable=False, unique=True),
        sa.Column('watch_time', sa.JSON(), nullable=False), sa.Column('source', sa.JSON(), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False), *time_columns(), sa.CheckConstraint('revision >= 1'))
    op.create_table('watch_runs',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('work_id', sa.String(36), sa.ForeignKey('works.id'), nullable=False),
        sa.Column('state', sa.String(16), nullable=False), sa.Column('result', sa.String(16)),
        sa.Column('start_time', sa.JSON(), nullable=False), sa.Column('end_time', sa.JSON(), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False), sa.Column('created_at', sa.String(40), nullable=False),
        sa.Column('state_reason', sa.String(24), nullable=False), sa.UniqueConstraint('id', 'work_id'),
        sa.CheckConstraint("state IN ('draft','active','paused','ended')"),
        sa.CheckConstraint("(state = 'ended' AND result IS NOT NULL AND result IN ('completed','abandoned','unknown')) OR "
                           "(state != 'ended' AND result IS NULL)"),
        sa.CheckConstraint('revision >= 1'), sa.CheckConstraint("state_reason IN ('explicit','external_state')"))
    op.create_index('ix_watch_runs_work_id', 'watch_runs', ['work_id'])
    op.create_index('uq_watch_runs_current', 'watch_runs', ['work_id'], unique=True,
                    sqlite_where=sa.text("state IN ('active','paused')"))
    op.create_table('watch_records',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('work_id', sa.String(36), sa.ForeignKey('works.id'), nullable=False),
        sa.Column('run_id', sa.String(36)), sa.Column('episode_id', sa.Integer()),
        sa.Column('kind', sa.String(24), nullable=False), sa.Column('watch_time', sa.JSON(), nullable=False),
        sa.Column('recorded_at', sa.String(40), nullable=False), sa.Column('source', sa.JSON(), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False), sa.Column('retracted', sa.Boolean(), nullable=False),
        *time_columns(),
        sa.ForeignKeyConstraint(['run_id', 'work_id'], ['watch_runs.id', 'watch_runs.work_id']),
        sa.ForeignKeyConstraint(['episode_id', 'work_id'], ['watch_episodes.episode_id', 'watch_episodes.work_id']),
        sa.CheckConstraint("kind IN ('started','paused','resumed','abandoned','episode_completed','work_completed')"),
        sa.CheckConstraint("(kind = 'episode_completed' AND episode_id IS NOT NULL) OR "
                           "(kind != 'episode_completed' AND episode_id IS NULL)"), sa.CheckConstraint('revision >= 1'))
    op.create_index('ix_watch_records_work_id', 'watch_records', ['work_id'])
    op.create_index('ix_watch_records_run_id', 'watch_records', ['run_id'])
    op.create_index('ix_watch_records_timeline', 'watch_records', ['retracted', 'time_upper', 'time_lower', 'id'])
    op.create_index('uq_watch_records_completion', 'watch_records', ['run_id'], unique=True,
                    sqlite_where=sa.text("kind = 'work_completed' AND retracted = 0 AND run_id IS NOT NULL"))
    op.create_table('resume_points',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('work_id', sa.String(36), sa.ForeignKey('works.id'), nullable=False),
        sa.Column('run_id', sa.String(36)), sa.Column('episode_id', sa.Integer(), nullable=False),
        sa.Column('position_seconds', sa.Float()), sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('updated_at', sa.String(40), nullable=False),
        sa.ForeignKeyConstraint(['run_id', 'work_id'], ['watch_runs.id', 'watch_runs.work_id']),
        sa.ForeignKeyConstraint(['episode_id', 'work_id'], ['watch_episodes.episode_id', 'watch_episodes.work_id']),
        sa.CheckConstraint('revision >= 1'),
        sa.CheckConstraint('position_seconds IS NULL OR position_seconds BETWEEN 0 AND 86400'))
    op.create_index('uq_resume_points_run', 'resume_points', ['work_id', 'run_id'], unique=True,
                    sqlite_where=sa.text('run_id IS NOT NULL'))
    op.create_index('uq_resume_points_independent', 'resume_points', ['work_id'], unique=True,
                    sqlite_where=sa.text('run_id IS NULL'))
    op.create_table('history_mutations',
        sa.Column('request_key', sa.String(36), primary_key=True),
        sa.Column('work_id', sa.String(36), sa.ForeignKey('works.id'), nullable=False),
        sa.Column('payload_hash', sa.String(64), nullable=False),
        sa.Column('result_http_status', sa.Integer(), nullable=False), sa.Column('result_body', sa.JSON(), nullable=False),
        sa.CheckConstraint('result_http_status IN (200,201)'))


def downgrade():
    # Nullable legacy times cannot be downgraded without inventing data.
    connection = op.get_bind()
    if connection.execute(sa.text('SELECT 1 FROM resource_notes WHERE updated_at IS NULL LIMIT 1')).first():
        raise ValueError('Cannot downgrade resources with unknown edit times; restore the pre-upgrade backup.')
    # Only explicit offline downgrade invokes these; normal runtime never migrates.
    for table in ('history_mutations', 'resume_points', 'watch_records', 'watch_runs', 'watch_baselines', 'watch_episodes'):
        op.drop_table(table)
    with op.batch_alter_table('resource_notes') as batch:
        batch.alter_column('updated_at', existing_type=sa.String(40), nullable=False)
