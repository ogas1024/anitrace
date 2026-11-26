"""Daily association schedules and rebuildable TMDB search results."""
from alembic import op
import sqlalchemy as sa

revision = '0011_association_jobs'
down_revision = '0010_tmdb_override'
branch_labels = depends_on = None


def upgrade():
    op.add_column('works', sa.Column('tmdb_mapping_target', sa.Text()))
    op.add_column('works', sa.Column('tmdb_search_target', sa.Text()))
    op.add_column('works', sa.Column('tmdb_suggestions', sa.JSON()))
    op.add_column('works', sa.Column('tmdb_checked_at', sa.String(40)))
    jobs = op.create_table('association_jobs',
        sa.Column('kind', sa.String(8), primary_key=True),
        sa.Column('interval_days', sa.Integer(), nullable=False),
        sa.Column('search_enabled', sa.Boolean(), nullable=False),
        sa.Column('state', sa.String(12), nullable=False),
        sa.Column('attempted_at', sa.String(40)),
        sa.Column('succeeded_at', sa.String(40)),
        sa.Column('message', sa.Text()))
    op.bulk_insert(jobs, [dict(kind=kind, interval_days=1, search_enabled=False, state='idle')
                          for kind in ('emby', 'tmdb')])


def downgrade():
    op.drop_table('association_jobs')
    op.drop_column('works', 'tmdb_suggestions')
    op.drop_column('works', 'tmdb_checked_at')
    op.drop_column('works', 'tmdb_search_target')
    op.drop_column('works', 'tmdb_mapping_target')
