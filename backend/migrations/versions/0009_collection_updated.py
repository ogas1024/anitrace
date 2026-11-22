"""Cache the upstream collection update time; old rows remain unknown."""
from alembic import op
import sqlalchemy as sa

revision = '0009_collection_updated'
down_revision = '0008_emby_watching'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('collection_snapshots', sa.Column('bangumi_updated_at', sa.String(40), nullable=True))


def downgrade():
    op.drop_column('collection_snapshots', 'bangumi_updated_at')
