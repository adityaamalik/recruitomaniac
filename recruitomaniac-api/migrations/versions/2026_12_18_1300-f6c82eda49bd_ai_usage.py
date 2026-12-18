"""Company budgets and candidate-specific inference metadata."""

import sqlalchemy as sa
from alembic import op

revision = "f6c82eda49bd"
down_revision = "e571ac40bf99"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("companies", sa.Column("monthly_ai_budget_usd", sa.Numeric(12, 6)))
    op.add_column("candidates", sa.Column("budget_paused_at_step", sa.String()))
    for table, field, name in (
        ("candidates", "candidate_id", "fk_ai_calls_candidate_trace"),
        ("jobs", "job_id", "fk_ai_calls_job_trace"),
    ):
        op.add_column("ai_calls", sa.Column(field, sa.Uuid()))
        op.create_foreign_key(
            name, "ai_calls", table, [field], ["id"], ondelete="SET NULL"
        )
    op.create_index("ix_ai_calls_candidate_id", "ai_calls", ["candidate_id"])
    op.add_column("ai_calls", sa.Column("operation_id", sa.Uuid()))
    op.add_column("ai_calls", sa.Column("step", sa.String()))
    op.add_column("ai_calls", sa.Column("validation", sa.String()))
    op.add_column("ai_calls", sa.Column("reserved_usd", sa.Numeric(12, 6)))


def downgrade():
    for field in (
        "reserved_usd",
        "validation",
        "step",
        "operation_id",
        "job_id",
        "candidate_id",
    ):
        op.drop_column("ai_calls", field)
    op.drop_column("candidates", "budget_paused_at_step")
    op.drop_column("companies", "monthly_ai_budget_usd")
