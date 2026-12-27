"""Private, resumable link reports for matched candidates."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "69df235bf710"
down_revision = "f6c82eda49bd"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "cv_link_checks",
        sa.Column(
            "candidate_id",
            sa.Uuid(),
            sa.ForeignKey("candidates.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("status", sa.String(), nullable=False, server_default="pending"),
        sa.Column("links", JSONB(none_as_null=True)),
        sa.Column("claim_until", sa.DateTime(timezone=True)),
        sa.Column("checked_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "status IN ('pending', 'done', 'failed')", name="ck_cv_link_checks_status"
        ),
    )
    op.execute("ALTER TABLE cv_link_checks ENABLE ROW LEVEL SECURITY")


def downgrade():
    op.drop_table("cv_link_checks")
