"""Queue existing and future candidate PDFs for profile extraction."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "c38fa206bde1"
down_revision = "f6318caf25d2"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "candidates",
        sa.Column(
            "profile_status", sa.String(), nullable=False, server_default="pending"
        ),
    )
    op.add_column("candidates", sa.Column("profile", JSONB()))
    op.add_column(
        "candidates",
        sa.Column("profile_call_id", sa.Uuid(), sa.ForeignKey("ai_calls.id")),
    )
    op.add_column("candidates", sa.Column("profile_error", sa.String()))
    op.add_column(
        "candidates", sa.Column("profile_claim_until", sa.DateTime(timezone=True))
    )
    op.create_check_constraint(
        "ck_candidates_profile_state",
        "candidates",
        "(profile_status = 'pending' AND profile IS NULL AND profile_error IS NULL AND profile_call_id IS NULL) OR "
        "(profile_status = 'done' AND profile IS NOT NULL AND profile_call_id IS NOT NULL AND profile_error IS NULL AND profile_claim_until IS NULL) OR "
        "(profile_status = 'failed' AND profile_error IS NOT NULL AND profile IS NULL AND profile_call_id IS NULL AND profile_claim_until IS NULL)",
    )
    op.create_index(
        "ix_candidates_pending_profiles",
        "candidates",
        ["created_at", "id"],
        postgresql_where=sa.text("profile_status = 'pending'"),
    )


def downgrade():
    op.drop_index("ix_candidates_pending_profiles", table_name="candidates")
    op.drop_constraint("ck_candidates_profile_state", "candidates")
    for name in (
        "profile_claim_until",
        "profile_error",
        "profile_call_id",
        "profile",
        "profile_status",
    ):
        op.drop_column("candidates", name)
