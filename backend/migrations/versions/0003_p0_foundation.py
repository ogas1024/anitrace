"""Production authentication and durable operation/provider foundation."""
from alembic import op
import sqlalchemy as sa

revision = "0003_p0_foundation"
down_revision = "0002_resource_tags"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("instance", sa.Column("id", sa.Integer(), primary_key=True),
                    sa.Column("mode", sa.String(16), nullable=False),
                    sa.CheckConstraint("id = 1"), sa.CheckConstraint("mode IN ('production','demo')"))
    # Every existing database belongs to the reference/demo era. Production init
    # marks only a genuinely new database; migrations never relabel old data.
    op.execute("INSERT INTO instance (id, mode) VALUES (1, 'demo')")
    op.create_table("sessions", sa.Column("token_hash", sa.String(64), primary_key=True),
                    sa.Column("username", sa.String(100), nullable=False),
                    sa.Column("credential_version", sa.String(64), nullable=False),
                    sa.Column("created_at", sa.String(40), nullable=False),
                    sa.Column("expires_at", sa.String(40), nullable=False))
    op.create_index("ix_sessions_expires_at", "sessions", ["expires_at"])
    op.create_table("preferences", sa.Column("id", sa.Integer(), primary_key=True),
                    sa.Column("show_ratings", sa.Boolean(), nullable=False), sa.CheckConstraint("id = 1"))
    op.execute("INSERT INTO preferences (id, show_ratings) VALUES (1, 0)")
    op.create_table("provider_state", sa.Column("provider", sa.String(16), primary_key=True),
                    sa.Column("identity", sa.String(200)), sa.Column("account_label", sa.String(200)),
                    sa.Column("config_fingerprint", sa.String(64)),
                    sa.Column("last_attempt_at", sa.String(40)), sa.Column("last_success_at", sa.String(40)),
                    sa.Column("error_code", sa.String(64)),
                    sa.CheckConstraint("provider IN ('bangumi','emby')"),
                    sa.CheckConstraint("identity IS NULL OR length(identity) > 0"),
                    sa.CheckConstraint("provider != 'bangumi' OR identity IS NULL OR "
                                       "(identity NOT GLOB '*[^0-9]*' AND identity GLOB '[1-9]*')"))
    op.execute("INSERT INTO provider_state (provider) VALUES ('bangumi'), ('emby')")
    op.create_table("operations", sa.Column("id", sa.String(36), primary_key=True),
                    sa.Column("kind", sa.String(24), nullable=False),
                    sa.Column("state", sa.String(16), nullable=False),
                    sa.Column("request_key", sa.String(36), unique=True),
                    sa.Column("work_id", sa.String(36), sa.ForeignKey("works.id")),
                    sa.Column("target_status", sa.String(16)), sa.Column("expected_revision", sa.Integer()),
                    sa.Column("payload_hash", sa.String(64)), sa.Column("created_at", sa.String(40), nullable=False),
                    sa.Column("finished_at", sa.String(40)), sa.Column("error_code", sa.String(64)),
                    sa.Column("error_message", sa.Text()), sa.Column("result_http_status", sa.Integer()),
                    sa.Column("result_body", sa.JSON(none_as_null=True)),
                    sa.CheckConstraint("kind IN ('collection_write','bangumi_sync','emby_sync')"),
                    sa.CheckConstraint("state IN ('queued','running','succeeded','failed','uncertain')"),
                    sa.CheckConstraint("(kind = 'collection_write' AND request_key IS NOT NULL AND work_id IS NOT NULL "
                                       "AND target_status IS NOT NULL AND target_status IN ('wish','watching','completed','on_hold','dropped') "
                                       "AND expected_revision IS NOT NULL AND expected_revision >= 0 AND payload_hash IS NOT NULL) OR "
                                       "(kind != 'collection_write' AND request_key IS NULL AND work_id IS NULL AND target_status IS NULL "
                                       "AND expected_revision IS NULL AND payload_hash IS NULL)"),
                    sa.CheckConstraint("(state IN ('queued','running','uncertain') AND finished_at IS NULL) OR "
                                       "(state IN ('succeeded','failed') AND finished_at IS NOT NULL)"))
    op.create_index("ix_operations_state", "operations", ["state"])


def downgrade():
    for table in ("operations", "provider_state", "preferences", "sessions", "instance"):
        op.drop_table(table)
