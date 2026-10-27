"""Local Bangumi baseline previews and portable permanent import identities."""
from alembic import op
import sqlalchemy as sa

revision = '0007_history_imports'
down_revision = '0006_watching_actions'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('history_imports',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('created_at', sa.String(40), nullable=False),
        sa.Column('result_body', sa.JSON(), nullable=False))
    op.create_table('history_import_identities',
        sa.Column('account_id', sa.String(200), primary_key=True),
        sa.Column('work_id', sa.String(36), sa.ForeignKey('works.id'), primary_key=True),
        sa.Column('import_id', sa.String(36), sa.ForeignKey('history_imports.id'), nullable=False))
    op.create_table('history_import_requests',
        sa.Column('request_key', sa.String(36), primary_key=True),
        sa.Column('import_id', sa.String(36), sa.ForeignKey('history_imports.id'), nullable=False),
        sa.Column('result_body', sa.JSON(), nullable=False))
    op.create_table('history_import_previews',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('account_id', sa.String(200), nullable=False),
        sa.Column('snapshot_hash', sa.String(64), nullable=False),
        sa.Column('history_hash', sa.String(64), nullable=False),
        sa.Column('expires_at', sa.String(40), nullable=False),
        sa.Column('items', sa.JSON(), nullable=False),
        sa.Column('counts', sa.JSON(), nullable=False))
    op.create_index('ix_history_import_previews_expires_at', 'history_import_previews', ['expires_at'])


def downgrade():
    if op.get_bind().execute(sa.text('SELECT 1 FROM history_imports LIMIT 1')).first():
        raise ValueError('History imports exist; restore the pre-upgrade backup with its matching application.')
    op.drop_table('history_import_previews')
    op.drop_table('history_import_requests')
    op.drop_table('history_import_identities')
    op.drop_table('history_imports')
