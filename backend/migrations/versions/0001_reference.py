"""Initial example: local works, collection snapshots and current resource notes."""
from alembic import op
import sqlalchemy as sa

revision = "0001_reference"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "works",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("bangumi_subject_id", sa.Integer(), nullable=False, unique=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("name_cn", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("image_url", sa.Text()),
        sa.Column("air_date", sa.String(32)),
        sa.Column("score", sa.Float()),
        sa.Column("rank", sa.Integer()),
        sa.Column("metadata_checked_at", sa.String(40), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.CheckConstraint("bangumi_subject_id > 0"),
    )
    op.create_table(
        "collection_snapshots",
        sa.Column("work_id", sa.String(36), sa.ForeignKey("works.id"), primary_key=True),
        sa.Column("present", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(16)),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("missing_runs", sa.Integer(), nullable=False),
        sa.Column("confirmed_at", sa.String(40)),
        sa.Column("first_collected_locally_at", sa.String(40)),
        sa.CheckConstraint("(present = 0 AND status IS NULL) OR "
                           "(present = 1 AND status IS NOT NULL AND status IN "
                           "('wish','watching','completed','on_hold','dropped'))"),
        sa.CheckConstraint("revision >= 0 AND missing_runs >= 0"),
    )
    op.create_table(
        "resource_notes",
        sa.Column("work_id", sa.String(36), sa.ForeignKey("works.id"), primary_key=True),
        sa.Column("source_url", sa.Text()),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
        sa.CheckConstraint("source_url IS NULL OR length(source_url) <= 4096"),
        sa.CheckConstraint("length(note) <= 2000"),
    )


def downgrade():
    op.drop_table("resource_notes")
    op.drop_table("collection_snapshots")
    op.drop_table("works")
