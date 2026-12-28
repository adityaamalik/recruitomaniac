"""Optional professional evidence report alongside existing private link checks."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "5b70cb2b39cd"
down_revision = "ae43de66a615"
branch_labels = None
depends_on = None


def upgrade():
    # NULL keeps historical applications out of automatic web research.
    op.add_column("cv_link_checks", sa.Column("research", JSONB()))
    op.add_column(
        "cv_link_checks", sa.Column("research_until", sa.DateTime(timezone=True))
    )


def downgrade():
    op.drop_column("cv_link_checks", "research_until")
    op.drop_column("cv_link_checks", "research")
