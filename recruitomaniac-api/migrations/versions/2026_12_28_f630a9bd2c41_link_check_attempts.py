"""Track consecutive attempts to finish a link validation batch."""

import sqlalchemy as sa
from alembic import op

revision = "f630a9bd2c41"
down_revision = "69df235bf710"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "cv_link_checks",
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index(
        "ix_cv_link_checks_pending",
        "cv_link_checks",
        ["claim_until"],
        postgresql_where=sa.text("status = 'pending'"),
    )


def downgrade():
    op.drop_index("ix_cv_link_checks_pending", table_name="cv_link_checks")
    op.drop_column("cv_link_checks", "attempts")
