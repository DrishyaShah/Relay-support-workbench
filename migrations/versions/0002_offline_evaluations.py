"""Save evidence snapshots and offline review results independently of answer delivery."""
from alembic import op
import sqlalchemy as sa
revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('relay_answer_runs', sa.Column('evaluation_input', sa.JSON))
    op.create_table('relay_answer_evaluations',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('answer_run_id', sa.String(36), sa.ForeignKey('relay_answer_runs.id', ondelete='CASCADE'), nullable=False),
        sa.Column('status', sa.String(12), nullable=False),
        sa.Column('evaluator_version', sa.String(64), nullable=False),
        sa.Column('provider', sa.String(32), nullable=False),
        sa.Column('model', sa.String(128), nullable=False),
        sa.Column('input_snapshot', sa.JSON, nullable=False),
        sa.Column('input_sha256', sa.String(64), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('finished_at', sa.DateTime(timezone=True)),
        sa.Column('result', sa.JSON),
        sa.Column('error_code', sa.String(64)),
        sa.Column('metrics', sa.JSON),
        sa.CheckConstraint("status in ('running','complete','failed')", name='ck_relay_evaluation_status'))
    op.create_index('ix_relay_evaluation_run_created', 'relay_answer_evaluations', ['answer_run_id','created_at'])


def downgrade():
    op.drop_table('relay_answer_evaluations')
    op.drop_column('relay_answer_runs', 'evaluation_input')
