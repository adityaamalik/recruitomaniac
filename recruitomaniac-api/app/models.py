"""The database tables, written as Python classes.

Each class is one table and each attribute is one column. After changing this
file, create a migration so the real database changes too (see the README).
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, func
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

    # Not a column: lets you read `job.created_by` to get the user who saved it.
    created_by: Mapped[User] = relationship()
