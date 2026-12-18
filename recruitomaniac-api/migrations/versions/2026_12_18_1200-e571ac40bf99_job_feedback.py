"""Recognize explicit description edits for local evaluation feedback."""

import sqlalchemy as sa
from alembic import op

revision = "e571ac40bf99"
down_revision = "d39b691234a1"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "jobs", sa.Column("description_edited_at", sa.DateTime(timezone=True))
    )


def downgrade():
    op.drop_column("jobs", "description_edited_at")
