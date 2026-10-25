"""Keep the source title and accepted tags; existing URLs/notes stay intact."""
from alembic import op
import sqlalchemy as sa

revision = "0002_resource_tags"
down_revision = "0001_reference"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("resource_notes", sa.Column("source_title", sa.Text(), nullable=True))
    op.add_column("resource_notes", sa.Column("tags", sa.JSON(), nullable=False, server_default="{}"))


def downgrade():
    op.drop_column("resource_notes", "tags")
    op.drop_column("resource_notes", "source_title")
