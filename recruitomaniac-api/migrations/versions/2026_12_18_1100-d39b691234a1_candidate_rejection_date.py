"""Record when a recruiter rejects a candidate."""

import sqlalchemy as sa
from alembic import op

revision = "d39b691234a1"
down_revision = "7845bd17fc23"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("candidates", sa.Column("rejected_at", sa.DateTime(timezone=True)))


def downgrade():
    op.drop_column("candidates", "rejected_at")
