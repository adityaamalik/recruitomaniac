"""match companies by email domain

Revision ID: 54695ac926ae
Revises: fff095c24022
Create Date: 2026-11-29 14:57:08.060973

Every company now has a unique email domain, and every user has a unique email
and a company. Nothing saved users or companies before this, so the tables are
empty. If you added rows by hand, delete them first, or this migration fails.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "54695ac926ae"
down_revision: str | Sequence[str] | None = "fff095c24022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("companies", sa.Column("domain", sa.String(), nullable=False))
    # The names are what PostgreSQL would pick itself: <table>_<column>_key.
    op.create_unique_constraint("companies_domain_key", "companies", ["domain"])
    op.alter_column("users", "email", existing_type=sa.VARCHAR(), nullable=False)
    op.alter_column("users", "company_id", existing_type=sa.UUID(), nullable=False)
    op.create_unique_constraint("users_email_key", "users", ["email"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint("users_email_key", "users", type_="unique")
    op.alter_column("users", "company_id", existing_type=sa.UUID(), nullable=True)
    op.alter_column("users", "email", existing_type=sa.VARCHAR(), nullable=True)
    op.drop_constraint("companies_domain_key", "companies", type_="unique")
    op.drop_column("companies", "domain")
