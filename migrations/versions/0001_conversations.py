"""Anonymous conversations, messages, answer attempts, and feedback."""
from alembic import op
import sqlalchemy as sa
revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('relay_visitor_sessions',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('token_hash', sa.String(64), nullable=False, unique=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False))
    op.create_table('relay_conversations',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('session_id', sa.String(36), sa.ForeignKey('relay_visitor_sessions.id', ondelete='CASCADE'), nullable=False),
        sa.Column('title', sa.String(100), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('next_sequence', sa.Integer, nullable=False),
        sa.Column('active_run_id', sa.String(36)),
        sa.Column('lease_expires_at', sa.DateTime(timezone=True)))
    op.create_table('relay_messages',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('conversation_id', sa.String(36), sa.ForeignKey('relay_conversations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('sequence', sa.Integer, nullable=False),
        sa.Column('role', sa.String(10), nullable=False),
        sa.Column('content', sa.Text, nullable=False),
        sa.Column('status', sa.String(12), nullable=False),
        sa.Column('client_request_id', sa.String(36)),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('conversation_id', 'sequence', name='uq_relay_message_sequence'),
        sa.UniqueConstraint('conversation_id', 'client_request_id', name='uq_relay_client_request'),
        sa.CheckConstraint("role in ('user','assistant')", name='ck_relay_message_role'),
        sa.CheckConstraint("status in ('complete','pending','failed')", name='ck_relay_message_status'))
    op.create_table('relay_answer_runs',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('conversation_id', sa.String(36), sa.ForeignKey('relay_conversations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('message_id', sa.String(36), sa.ForeignKey('relay_messages.id', ondelete='CASCADE'), nullable=False),
        sa.Column('request_key', sa.String(36), nullable=False),
        sa.Column('attempt', sa.Integer, nullable=False),
        sa.Column('status', sa.String(12), nullable=False),
        sa.Column('provider', sa.String(32), nullable=False),
        sa.Column('model', sa.String(128), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('finished_at', sa.DateTime(timezone=True)),
        sa.Column('result', sa.JSON),
        sa.Column('error_code', sa.String(64)),
        sa.Column('metrics', sa.JSON),
        sa.UniqueConstraint('conversation_id', 'request_key', name='uq_relay_run_request'),
        sa.UniqueConstraint('message_id', 'attempt', name='uq_relay_run_attempt'),
        sa.CheckConstraint("status in ('pending','complete','failed')", name='ck_relay_run_status'))
    op.create_table('relay_message_feedback',
        sa.Column('message_id', sa.String(36), sa.ForeignKey('relay_messages.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('helpful', sa.Integer, nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint('helpful in (0,1)', name='ck_relay_feedback_value'))
    op.create_index('ix_relay_conversation_owner_activity', 'relay_conversations', ['session_id','updated_at'])
    op.create_index('ix_relay_run_message_created', 'relay_answer_runs', ['message_id','created_at'])
    op.create_index('ix_relay_session_expiry', 'relay_visitor_sessions', ['expires_at'])


def downgrade():
    for table in ['relay_message_feedback', 'relay_answer_runs', 'relay_messages', 'relay_conversations', 'relay_visitor_sessions']:
        op.drop_table(table)
