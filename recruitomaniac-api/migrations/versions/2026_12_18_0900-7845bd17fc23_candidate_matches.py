"""Store a reviewable job match separately from the recruiter's hiring decision."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "7845bd17fc23"
down_revision = "c38fa206bde1"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "candidates",
        sa.Column(
            "match_status", sa.String(), nullable=False, server_default="pending"
        ),
    )
    op.add_column("candidates", sa.Column("match_result", JSONB()))
    op.add_column("candidates", sa.Column("match_key", sa.String()))
    op.add_column(
        "candidates",
        sa.Column("match_call_id", sa.Uuid(), sa.ForeignKey("ai_calls.id")),
    )
    op.add_column(
        "candidates", sa.Column("match_claim_until", sa.DateTime(timezone=True))
    )


def downgrade():
    for column in (
        "match_claim_until",
        "match_call_id",
        "match_key",
        "match_result",
        "match_status",
    ):
        op.drop_column("candidates", column)
