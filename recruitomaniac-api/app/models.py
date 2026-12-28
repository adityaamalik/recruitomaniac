"""The database tables, written as Python classes.

Each class is one table and each attribute is one column. After changing this
file, create a migration so the real database changes too (see the README).
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """Every model inherits from this, so SQLAlchemy and Alembic can find them all."""


class Company(Base):
    """A company that uses Recruitomaniac to hire."""

    __tablename__ = "companies"

    # A random ID, made by Python when the company is created.
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str]
    monthly_ai_budget_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    # The part after "@" in its users' emails, e.g. "acme.de". `unique=True` means
    # two companies can never have the same domain.
    domain: Mapped[str] = mapped_column(unique=True)
    # Filled in by the database with the current date and time.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    # Not a column: lets you read `company.users` to get its users.
    users: Mapped[list["User"]] = relationship(back_populates="company")


class User(Base):
    """A person who logs in to Recruitomaniac, such as a recruiter."""

    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("id", "company_id", name="uq_users_id_company"),)

    # A random ID. It's the "sub" in the user's login token (`CurrentUser.id`).
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # The work email they log in with, in lowercase. Each email has one account.
    email: Mapped[str] = mapped_column(unique=True)
    # Every user belongs to the company of their email's domain.
    # `index=True` makes finding a company's users fast.
    company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.id"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    # Not a column: lets you read `user.company` to get the company.
    company: Mapped[Company] = relationship(back_populates="users")


class Job(Base):
    """A job opening: the recruiter's brief and the job description written from it."""

    __tablename__ = "jobs"
    __table_args__ = (UniqueConstraint("id", "company_id", name="uq_jobs_id_company"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Jobs belong to a company: everyone in the company can see them.
    company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.id"), index=True
    )
    # Who saved it.
    created_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    # What the recruiter wrote, so they can see what the description was made from.
    brief: Mapped[str]
    # The job description, in the format of `JobDescription` (app/ai/job_description.py).
    # JSONB stores JSON in one column, so new fields don't need a new migration.
    description: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # "draft" for now. "ready" comes when recruiters can review and edit jobs (#17).
    status: Mapped[str] = mapped_column(server_default="draft")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # `onupdate` sets it to the current time whenever the row changes.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    description_edited_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )

    # The AI call that wrote the first version, to know which model and prompt
    # version made it. Empty for jobs saved before AI calls were recorded.
    # ondelete="SET NULL": if old AI call records are deleted, the job stays.
    ai_call_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("ai_calls.id", ondelete="SET NULL")
    )

    # Not a column: lets you read `job.created_by` to get the user who saved it.
    created_by: Mapped[User] = relationship()


class Candidate(Base):
    """One CV uploaded by a recruiter for a particular job."""

    __tablename__ = "candidates"
    # Check the company together with each ID so both the job and the uploader
    # must belong to the company on the candidate record.
    __table_args__ = (
        CheckConstraint(
            "(profile_status = 'pending' AND profile IS NULL AND profile_error IS NULL AND profile_call_id IS NULL) OR "
            "(profile_status = 'done' AND profile IS NOT NULL AND profile_call_id IS NOT NULL AND profile_error IS NULL AND profile_claim_until IS NULL) OR "
            "(profile_status = 'failed' AND profile_error IS NOT NULL AND profile IS NULL AND profile_call_id IS NULL AND profile_claim_until IS NULL)",
            name="ck_candidates_profile_state",
        ),
        Index(
            "ix_candidates_pending_profiles",
            "created_at",
            "id",
            postgresql_where=text("profile_status = 'pending'"),
        ),
        ForeignKeyConstraint(
            ["opening_id", "job_id"],
            ["openings.id", "openings.job_id"],
            name="fk_candidates_opening_job",
        ),
        CheckConstraint(
            "(uploaded_by_id IS NOT NULL AND opening_id IS NULL AND applicant_id IS NULL AND application IS NULL) OR "
            "(uploaded_by_id IS NULL AND opening_id IS NOT NULL AND applicant_id IS NOT NULL AND application IS NOT NULL)",
            name="ck_candidates_intake_source",
        ),
        ForeignKeyConstraint(
            ["job_id", "company_id"],
            ["jobs.id", "jobs.company_id"],
            name="fk_candidates_job_company",
        ),
        ForeignKeyConstraint(
            ["uploaded_by_id", "company_id"],
            ["users.id", "users.company_id"],
            name="fk_candidates_uploader_company",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id"))
    job_id: Mapped[uuid.UUID] = mapped_column(index=True)
    uploaded_by_id: Mapped[uuid.UUID | None]
    opening_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    applicant_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("applicants.id"))
    application: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    original_filename: Mapped[str]
    # Two recruiters may upload files called "CV.pdf". Each gets its own object.
    storage_path: Mapped[str] = mapped_column(unique=True)
    status: Mapped[str] = mapped_column(server_default="new")
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    budget_paused_at_step: Mapped[str | None]
    match_status: Mapped[str] = mapped_column(server_default="pending")
    match_result: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB(none_as_null=True)
    )
    match_key: Mapped[str | None]
    match_call_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ai_calls.id"))
    match_claim_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    profile_status: Mapped[str] = mapped_column(server_default="pending")
    profile: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    profile_call_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ai_calls.id"))
    profile_error: Mapped[str | None]
    profile_claim_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class CvLinkCheck(Base):
    __tablename__ = "cv_link_checks"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'done', 'failed')", name="ck_cv_link_checks_status"
        ),
        Index(
            "ix_cv_link_checks_pending",
            "claim_until",
            postgresql_where=text("status = 'pending'"),
        ),
    )

    candidate_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), primary_key=True
    )
    status: Mapped[str] = mapped_column(server_default="pending")
    attempts: Mapped[int] = mapped_column(server_default="0")
    research: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    research_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    links: Mapped[list[dict] | None] = mapped_column(JSONB(none_as_null=True))
    claim_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AiCall(Base):
    """One attempt to get an answer from an AI model, and what it cost.

    A retried call has one row per attempt. Only facts about the call are stored,
    never what was sent or answered: those can contain personal data, like CVs.
    """

    __tablename__ = "ai_calls"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Whose AI use this was, to show each company its own costs.
    company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.id"), index=True
    )
    candidate_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(
            "candidates.id",
            name="fk_ai_calls_candidate_trace",
            use_alter=True,
            ondelete="SET NULL",
        ),
        index=True,
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(
            "jobs.id", name="fk_ai_calls_job_trace", use_alter=True, ondelete="SET NULL"
        )
    )
    operation_id: Mapped[uuid.UUID | None]
    step: Mapped[str | None]
    validation: Mapped[str | None]
    reserved_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    # What it was for, such as "job_description".
    feature: Mapped[str]
    # Where the model ran: "gemini" (Google's servers) or "ollama" (this computer).
    provider: Mapped[str]
    # Such as "gemini-3.5-flash-lite" or "qwen3.5:latest".
    model: Mapped[str]
    # Which prompt file was used, such as "job_description.v1".
    prompt_version: Mapped[str]
    # 1 for the first try, 2 for the first retry, and so on.
    attempt: Mapped[int]
    succeeded: Mapped[bool]
    # What went wrong, such as "429 RESOURCE_EXHAUSTED". Empty when it worked.
    error: Mapped[str | None]
    # Empty when the model never answered, for example after a timeout.
    input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]
    # In US dollars. Numeric stores exact decimals, unlike floats, which round.
    # 6 decimal places, because one call can cost a fraction of a cent.
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    duration_ms: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Opening(Base):
    """A public posting made from a particular version of a saved description."""

    __tablename__ = "openings"
    __table_args__ = (UniqueConstraint("id", "job_id", name="uq_openings_id_job"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id"), index=True)
    description: Mapped[dict[str, Any]] = mapped_column(JSONB)
    questions: Mapped[list[str]] = mapped_column(JSONB)
    is_open: Mapped[bool] = mapped_column(server_default="true")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Applicant(Base):
    """A candidate identity shared across their applications, separate from recruiter login."""

    __tablename__ = "applicants"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(unique=True)


class SourcingReport(Base):
    """The latest search and last successful set of prospects for one public opening."""

    __tablename__ = "sourcing_reports"
    opening_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("openings.id", ondelete="CASCADE"), primary_key=True
    )
    # A report with a live claim is running. An expired claim can be replaced on request.
    run_id: Mapped[uuid.UUID | None]
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None]
    prospects: Mapped[list[dict]] = mapped_column(JSONB, server_default="[]")


class ReviewedMatch(Base):
    """Freeze the inputs and result once, when someone first reviews this run."""

    __tablename__ = "reviewed_matches"

    # The AI call already records the provider, model and prompt version.
    call_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ai_calls.id"), primary_key=True
    )
    candidate_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), index=True
    )
    inputs: Mapped[dict[str, Any]] = mapped_column(JSONB)
    result: Mapped[dict[str, Any]] = mapped_column(JSONB)


class MatchFeedback(Base):
    """One editable assessment per recruiter and target within a reviewed run."""

    __tablename__ = "match_feedback"

    call_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("reviewed_matches.call_id", ondelete="CASCADE"), primary_key=True
    )
    reviewer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    section: Mapped[str] = mapped_column(primary_key=True)
    position: Mapped[int] = mapped_column(primary_key=True)
    assessment: Mapped[str]
    expected_score: Mapped[int | None]
    comment: Mapped[str | None]
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
