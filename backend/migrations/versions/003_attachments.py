from alembic import op
import sqlalchemy as sa

revision = '003'
down_revision = '002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('attachments',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('conversation_id', sa.String(36), sa.ForeignKey('conversations.id'), nullable=False),
        sa.Column('message_id', sa.Integer(), sa.ForeignKey('messages.id'), nullable=True),
        sa.Column('run_id', sa.String(36), sa.ForeignKey('runs.id'), nullable=True),
        sa.Column('name', sa.String(180), nullable=False),
        sa.Column('media_type', sa.String(80), nullable=False),
        sa.Column('size', sa.Integer(), nullable=False),
        sa.Column('sha256', sa.String(64), nullable=False),
        sa.Column('content', sa.LargeBinary(), nullable=False),
        sa.Column('created_at', sa.Float(), nullable=False),
    )
    for column in ('conversation_id', 'message_id', 'run_id'):
        op.create_index('ix_attachments_' + column, 'attachments', [column])


def downgrade() -> None:
    op.drop_table('attachments')
