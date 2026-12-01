"""Persist shared Relay request admission counters."""

from alembic import op
import sqlalchemy as sa

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'relay_rate_limits',
        sa.Column('key', sa.String(100), primary_key=True),
        sa.Column('window_start', sa.BigInteger(), nullable=False),
        sa.Column('used', sa.Integer(), nullable=False),
    )
    op.create_index('ix_relay_rate_limits_window', 'relay_rate_limits', ['window_start'])


def downgrade():
    op.drop_table('relay_rate_limits')
