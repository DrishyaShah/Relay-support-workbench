"""Bind seeded support cases to read-only fixture snapshots."""

from alembic import op
import sqlalchemy as sa

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'relay_support_demo_cases',
        sa.Column('case_id', sa.String(36), sa.ForeignKey('relay_support_cases.id', ondelete='CASCADE'),
                  primary_key=True),
        sa.Column('snapshot_id', sa.String(64), nullable=False),
        sa.Column('fixture_case_id', sa.String(64), nullable=False),
        sa.UniqueConstraint('snapshot_id', 'fixture_case_id', name='uq_relay_demo_fixture_case'),
    )


def downgrade():
    op.drop_table('relay_support_demo_cases')
