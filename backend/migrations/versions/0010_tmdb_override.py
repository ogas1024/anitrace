"""Keep user-corrected TMDB navigation separate from synchronized metadata."""
from alembic import op
import sqlalchemy as sa

revision = '0010_tmdb_override'
down_revision = '0009_collection_updated'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('works', sa.Column('tmdb_override', sa.Text(), nullable=True))


def downgrade():
    op.drop_column('works', 'tmdb_override')
