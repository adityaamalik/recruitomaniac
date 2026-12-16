"""Support public applicants alongside recruiter-uploaded candidate records."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "f6318caf25d2"
down_revision = "824a75ad8f01"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "applicants",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("email", sa.String(), unique=True, nullable=False),
    )
    op.execute("ALTER TABLE applicants ENABLE ROW LEVEL SECURITY")
    op.create_unique_constraint("uq_openings_id_job", "openings", ["id", "job_id"])
    op.alter_column("candidates", "uploaded_by_id", nullable=True)
    op.add_column(
        "candidates",
        sa.Column(
            "applicant_id",
            sa.Uuid(),
            sa.ForeignKey("applicants.id", name="fk_candidates_applicant"),
        ),
    )
    op.add_column("candidates", sa.Column("opening_id", sa.Uuid()))
    op.add_column("candidates", sa.Column("application", JSONB()))
    op.create_index("ix_candidates_opening_id", "candidates", ["opening_id"])
    op.create_foreign_key(
        "fk_candidates_opening_job",
        "candidates",
        "openings",
        ["opening_id", "job_id"],
        ["id", "job_id"],
    )
    op.create_check_constraint(
        "ck_candidates_intake_source",
        "candidates",
        "(uploaded_by_id IS NOT NULL AND opening_id IS NULL AND applicant_id IS NULL AND application IS NULL) OR "
        "(uploaded_by_id IS NULL AND opening_id IS NOT NULL AND applicant_id IS NOT NULL AND application IS NOT NULL)",
    )


def downgrade():
    # If applications exist, PostgreSQL refuses this downgrade before any data is lost.
    op.alter_column("candidates", "uploaded_by_id", nullable=False)
    op.drop_constraint("ck_candidates_intake_source", "candidates")
    op.drop_constraint("fk_candidates_opening_job", "candidates")
    op.drop_column("candidates", "opening_id")
    op.drop_column("candidates", "applicant_id")
    op.drop_column("candidates", "application")
    op.drop_constraint("uq_openings_id_job", "openings")
    op.drop_table("applicants")
