"""Paper trading practice aggregates and atomic request receipts."""
from alembic import op
import sqlalchemy as sa

revision = '0013_paper_trading'
down_revision = '0012_merge_catalog_beta'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('paper_practices', sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('owner_id', sa.String(36), sa.ForeignKey('user_accounts.id'), nullable=False),
        sa.Column('status', sa.String(12), nullable=False), sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('data', sa.JSON(), nullable=False))
    op.create_index('ix_paper_practices_owner_id', 'paper_practices', ['owner_id'])
    op.create_index('uq_paper_active_owner', 'paper_practices', ['owner_id'], unique=True,
        sqlite_where=sa.text("status = 'active'"), postgresql_where=sa.text("status = 'active'"))
    op.create_table('paper_requests',
        sa.Column('owner_id', sa.String(36), sa.ForeignKey('user_accounts.id'), primary_key=True),
        sa.Column('request_id', sa.String(36), primary_key=True),
        sa.Column('fingerprint', sa.String(64), nullable=False), sa.Column('result', sa.JSON(), nullable=False))


def downgrade():
    op.drop_table('paper_requests')
    op.drop_index('uq_paper_active_owner', table_name='paper_practices')
    op.drop_index('ix_paper_practices_owner_id', table_name='paper_practices')
    op.drop_table('paper_practices')
