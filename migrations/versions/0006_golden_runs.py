"""Persist staff-run synthetic golden dataset comparisons."""

from alembic import op
import sqlalchemy as sa

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'relay_golden_runs',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('status', sa.String(12), nullable=False),
        sa.Column('active_slot', sa.Integer(), unique=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('deadline', sa.DateTime(timezone=True), nullable=False),
        sa.Column('config', sa.JSON(), nullable=False),
        sa.Column('result', sa.JSON()),
        sa.Column('error_code', sa.String(64)),
        sa.CheckConstraint("status in ('running','complete','failed')", name='ck_relay_golden_status'),
    )


def downgrade():
    op.drop_table('relay_golden_runs')
