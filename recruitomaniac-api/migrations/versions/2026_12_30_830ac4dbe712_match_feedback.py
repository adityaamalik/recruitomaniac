"""Private recruiter labels and one snapshot per reviewed match."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "830ac4dbe712"
down_revision = "5b70cb2b39cd"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "reviewed_matches",
        sa.Column("call_id", sa.Uuid(), sa.ForeignKey("ai_calls.id"), primary_key=True),
        sa.Column(
            "candidate_id",
            sa.Uuid(),
            sa.ForeignKey("candidates.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("inputs", JSONB(), nullable=False),
        sa.Column("result", JSONB(), nullable=False),
    )
    op.create_index(
        "ix_reviewed_matches_candidate_id", "reviewed_matches", ["candidate_id"]
    )
    op.execute("ALTER TABLE reviewed_matches ENABLE ROW LEVEL SECURITY")
    op.create_table(
        "match_feedback",
        sa.Column(
            "call_id",
            sa.Uuid(),
            sa.ForeignKey("reviewed_matches.call_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "reviewer_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("section", sa.String(), primary_key=True),
        sa.Column("position", sa.Integer(), primary_key=True),
        sa.Column("assessment", sa.String(), nullable=False),
        sa.Column("expected_score", sa.Integer()),
        sa.Column("comment", sa.String()),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.execute("ALTER TABLE match_feedback ENABLE ROW LEVEL SECURITY")


def downgrade():
    op.drop_table("match_feedback")
    op.drop_table("reviewed_matches")
