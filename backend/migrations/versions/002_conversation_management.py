from alembic import op
import sqlalchemy as sa

revision = '002'
down_revision = '001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('conversations', sa.Column('pinned', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('conversations', sa.Column('archived', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column('conversations', 'archived')
    op.drop_column('conversations', 'pinned')
