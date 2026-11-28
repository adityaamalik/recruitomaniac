"""The database tables, written as Python classes.

Each class is one table and each attribute is one column. After changing this
file, create a migration so the real database changes too (see the README).
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """Every model inherits from this, so SQLAlchemy and Alembic can find them all."""


class Company(Base):
    """A company that uses Recruitomaniac to hire."""

    __tablename__ = "companies"

    # A random ID, made by Python when the company is created.
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str]
    # Filled in by the database with the current date and time.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    # Not a column: lets you read `company.users` to get its users.
    users: Mapped[list["User"]] = relationship(back_populates="company")


class User(Base):
    """A person who logs in to Recruitomaniac, such as a recruiter."""

    __tablename__ = "users"

    # The same ID as the user's Supabase login: the "sub" in their token,
    # which our API reads as `CurrentUser.id`.
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    # `| None` means the column may be empty (NULL).
    email: Mapped[str | None]
    # Empty until the user creates or joins a company.
    # `index=True` makes finding a company's users fast.
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("companies.id"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    # Not a column: lets you read `user.company` to get the company.
    company: Mapped[Company | None] = relationship(back_populates="users")
