"""Store customer-shared support case snapshots."""

from alembic import op
import sqlalchemy as sa

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'relay_support_cases',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('conversation_id', sa.String(36),
                  sa.ForeignKey('relay_conversations.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('title', sa.String(100), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('transcript', sa.JSON, nullable=False),
        sa.UniqueConstraint('conversation_id', name='uq_relay_case_conversation'),
    )


def downgrade():
    op.drop_table('relay_support_cases')
