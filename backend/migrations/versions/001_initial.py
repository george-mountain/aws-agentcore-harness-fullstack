"""Initial application schema. Future changes require a new explicit migration."""
from alembic import op
import sqlalchemy as sa
revision = '001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('users', sa.Column('id', sa.String(36), primary_key=True),
                    sa.Column('email', sa.String(254), nullable=False, unique=True),
                    sa.Column('password_hash', sa.Text, nullable=False))
    op.create_table('conversations', sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('user_id', sa.String(36), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('title', sa.String(120), nullable=False), sa.Column('session_id', sa.String(36), nullable=False),
        sa.Column('fresh_session', sa.Boolean, nullable=False), sa.Column('updated_at', sa.Float, nullable=False),
        sa.Column('session_started_at', sa.Float, nullable=False))
    op.create_index('ix_conversations_user_id', 'conversations', ['user_id'])
    op.create_table('messages', sa.Column('id', sa.Integer, primary_key=True),
        sa.Column('conversation_id', sa.String(36), sa.ForeignKey('conversations.id'), nullable=False),
        sa.Column('role', sa.String(16), nullable=False), sa.Column('content', sa.Text, nullable=False),
        sa.Column('status', sa.String(24), nullable=False), sa.Column('created_at', sa.Float, nullable=False))
    op.create_index('ix_messages_conversation_id', 'messages', ['conversation_id'])
    op.create_table('runs', sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('request_id', sa.String(36), nullable=False, unique=True),
        sa.Column('conversation_id', sa.String(36), sa.ForeignKey('conversations.id'), nullable=False),
        sa.Column('prompt', sa.Text, nullable=False), sa.Column('status', sa.String(24), nullable=False),
        sa.Column('cancel_requested', sa.Boolean, nullable=False), sa.Column('created_at', sa.Float, nullable=False),
        sa.Column('finished_at', sa.Float))
    op.create_index('ix_runs_conversation_id', 'runs', ['conversation_id'])
    op.create_table('events', sa.Column('id', sa.Integer, primary_key=True),
        sa.Column('run_id', sa.String(36), sa.ForeignKey('runs.id'), nullable=False),
        sa.Column('sequence', sa.Integer, nullable=False), sa.Column('payload', sa.Text, nullable=False),
        sa.UniqueConstraint('run_id', 'sequence'))
    op.create_index('ix_events_run_id', 'events', ['run_id'])
    op.create_table('orders', sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('user_id', sa.String(36), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('item', sa.String(200), nullable=False), sa.Column('status', sa.String(32), nullable=False),
        sa.Column('delivery', sa.String(100), nullable=False))
    op.create_index('ix_orders_user_id', 'orders', ['user_id'])


def downgrade():
    for table in ['orders', 'events', 'runs', 'messages', 'conversations', 'users']:
        op.drop_table(table)
