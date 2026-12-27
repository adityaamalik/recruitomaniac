"""Private per-opening reports for recruiter-initiated sourcing."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "ae43de66a615"
down_revision = "f630a9bd2c41"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "sourcing_reports",
        sa.Column(
            "opening_id",
            sa.Uuid(),
            sa.ForeignKey("openings.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("run_id", sa.Uuid()),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("error", sa.String()),
        sa.Column("prospects", JSONB(), nullable=False, server_default="[]"),
    )
    op.execute("ALTER TABLE sourcing_reports ENABLE ROW LEVEL SECURITY")


def downgrade():
    op.drop_table("sourcing_reports")
