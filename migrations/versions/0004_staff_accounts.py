"""Add individual staff accounts, revocable sessions, and support case descriptions."""

from alembic import op
import sqlalchemy as sa

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('relay_support_cases', sa.Column('description', sa.Text(), nullable=True))
    op.create_table(
        'relay_staff_users',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('email', sa.String(254), nullable=False, unique=True),
        sa.Column('password_hash', sa.String(100), nullable=False),
        sa.Column('active', sa.Boolean(), nullable=False),
    )
    op.create_table(
        'relay_staff_sessions',
        sa.Column('token_hash', sa.String(64), primary_key=True),
        sa.Column('staff_id', sa.String(36), sa.ForeignKey('relay_staff_users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_relay_staff_sessions_staff', 'relay_staff_sessions', ['staff_id'])


def downgrade():
    op.drop_table('relay_staff_sessions')
    op.drop_table('relay_staff_users')
    op.drop_column('relay_support_cases', 'description')
