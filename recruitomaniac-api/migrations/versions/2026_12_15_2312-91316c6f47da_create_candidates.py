"""Create candidates for recruiter-uploaded CVs."""

import sqlalchemy as sa
from alembic import op

revision = "91316c6f47da"
down_revision = "b470e2d3552c"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # PostgreSQL requires a unique key on each exact pair a foreign key targets.
    op.create_unique_constraint("uq_jobs_id_company", "jobs", ["id", "company_id"])
    op.create_unique_constraint("uq_users_id_company", "users", ["id", "company_id"])
    op.create_table(
        "candidates",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "company_id", sa.Uuid(), sa.ForeignKey("companies.id"), nullable=False
        ),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("uploaded_by_id", sa.Uuid(), nullable=False),
        sa.Column("original_filename", sa.String(), nullable=False),
        sa.Column("storage_path", sa.String(), nullable=False, unique=True),
        sa.Column("status", sa.String(), server_default="new", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["job_id", "company_id"],
            ["jobs.id", "jobs.company_id"],
            name="fk_candidates_job_company",
        ),
        sa.ForeignKeyConstraint(
            ["uploaded_by_id", "company_id"],
            ["users.id", "users.company_id"],
            name="fk_candidates_uploader_company",
        ),
    )
    op.create_index("ix_candidates_job_id", "candidates", ["job_id"])
    op.execute("ALTER TABLE candidates ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("candidates")
    op.drop_constraint("uq_users_id_company", "users", type_="unique")
    op.drop_constraint("uq_jobs_id_company", "jobs", type_="unique")
