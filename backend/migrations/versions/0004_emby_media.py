"""Confirmed media targets and disposable observations; preserve all existing data."""
from alembic import op
import sqlalchemy as sa

revision = '0004_emby_media'
down_revision = '0003_p0_foundation'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('media_bindings',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('work_id', sa.String(36), sa.ForeignKey('works.id'), nullable=False),
        sa.Column('kind', sa.String(16), nullable=False),
        sa.Column('emby_server_id', sa.String(200), nullable=False),
        sa.Column('emby_item_id', sa.String(200)), sa.Column('tmdb_id', sa.String(200)),
        sa.Column('season_number', sa.Integer()), sa.Column('episode_start', sa.Integer()), sa.Column('episode_end', sa.Integer()),
        sa.Column('confirmed_at', sa.String(40), nullable=False),
        sa.CheckConstraint("kind IN ('movie','season')"), sa.CheckConstraint('length(emby_server_id) > 0'),
        sa.CheckConstraint("(kind = 'movie' AND season_number IS NULL AND episode_start IS NULL AND episode_end IS NULL) OR "
                           "(kind = 'season' AND season_number IS NOT NULL AND season_number >= 0 AND "
                           "((episode_start IS NULL AND episode_end IS NULL) OR "
                           "(episode_start IS NOT NULL AND episode_end IS NOT NULL AND episode_start >= 0 AND episode_end >= episode_start)))"))
    op.create_index('ix_media_bindings_work_id', 'media_bindings', ['work_id'])
    op.create_table('media_observations',
        sa.Column('binding_id', sa.String(36), sa.ForeignKey('media_bindings.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('state', sa.String(16), nullable=False), sa.Column('last_known_state', sa.String(16)),
        sa.Column('checked_at', sa.String(40)), sa.Column('attempted_at', sa.String(40), nullable=False),
        sa.Column('reason', sa.String(64)), sa.Column('config_fingerprint', sa.String(64), nullable=False),
        sa.CheckConstraint("state IN ('present','absent','unknown')"),
        sa.CheckConstraint("last_known_state IS NULL OR last_known_state IN ('present','absent')"))


def downgrade():
    op.drop_table('media_observations')
    op.drop_table('media_bindings')
