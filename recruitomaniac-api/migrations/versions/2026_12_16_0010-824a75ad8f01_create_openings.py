"""Publish openings separately from saved job descriptions."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "824a75ad8f01"
down_revision = "91316c6f47da"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "openings",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id"), nullable=False),
        sa.Column("description", JSONB(), nullable=False),
        sa.Column("questions", JSONB(), nullable=False),
        sa.Column("is_open", sa.Boolean(), server_default="true", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_openings_job_id", "openings", ["job_id"])
    op.execute("ALTER TABLE openings ENABLE ROW LEVEL SECURITY")


def downgrade():
    op.drop_table("openings")
