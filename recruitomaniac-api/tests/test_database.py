"""Tests that use a real PostgreSQL database (TEST_DATABASE_URL, see conftest.py).

They run the migrations, check the tables, and save some rows. Every test that uses
the `migrated_database` or `db` fixture is skipped when there's no test database.
"""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import engine, get_db, make_database_url
from app.models import Candidate, Company, Job, User

# Alembic's settings file, in the recruitomaniac-api folder.
alembic_config = Config(Path(__file__).parent.parent / "alembic.ini")


@pytest.fixture
def db(migrated_database):
    """A session whose changes are thrown away after the test (rollback)."""
    with Session(engine) as session:
        yield session
        session.rollback()


def test_database_url_always_uses_psycopg():
    # This test doesn't need a database: it only checks the address.
    url = make_database_url("postgresql://user:secret@db.example.com:5432/postgres")
    assert url.drivername == "postgresql+psycopg"
    assert url.host == "db.example.com"
    assert url.password == "secret"


def test_migrations_create_the_tables(migrated_database):
    tables = inspect(engine).get_table_names()
    assert "companies" in tables
    assert "users" in tables
    assert "candidates" in tables
    assert "reviewed_matches" in tables
    assert "match_feedback" in tables


def test_models_match_the_migrations(migrated_database):
    # Fails if someone changed app/models.py but didn't create a migration.
    command.check(alembic_config)


def test_every_table_has_row_level_security(migrated_database):
    # Lists tables in the public schema where row level security is off.
    # A new table needs the "ENABLE ROW LEVEL SECURITY" line in its migration.
    query = text("""
        SELECT c.relname FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind = 'r' AND NOT c.relrowsecurity
    """)
    with engine.connect() as connection:
        unprotected = connection.scalars(query).all()
    assert unprotected == []


def test_save_a_company_with_a_user(db):
    company = Company(name="Acme", domain="acme.de")
    user = User(email="recruiter@acme.de", company=company)
    db.add_all([company, user])
    db.flush()  # send the rows to the database (the rollback removes them later)

    saved = db.scalars(select(User).where(User.email == "recruiter@acme.de")).one()
    assert saved.company.name == "Acme"
    assert company.users == [saved]
    assert saved.created_at is not None  # filled in by the database


def test_user_needs_a_company(db):
    db.add(User(email="recruiter@acme.de"))
    with pytest.raises(IntegrityError):  # the database refuses the row
        db.flush()


def test_two_companies_cannot_have_the_same_domain(db):
    db.add_all(
        [
            Company(name="Acme", domain="acme.de"),
            Company(name="Acme 2", domain="acme.de"),
        ]
    )
    with pytest.raises(IntegrityError):
        db.flush()


def test_two_users_cannot_have_the_same_email(db):
    company = Company(name="Acme", domain="acme.de")
    db.add_all(
        [
            User(email="jane@acme.de", company=company),
            User(email="jane@acme.de", company=company),
        ]
    )
    with pytest.raises(IntegrityError):
        db.flush()


def candidate_for_job(db, domain):
    """Save a recruiter and a job, then build a candidate ready to insert."""
    recruiter = User(
        email=f"recruiter@{domain}", company=Company(name=domain, domain=domain)
    )
    db.add(recruiter)
    db.flush()
    job = Job(
        company_id=recruiter.company_id,
        created_by=recruiter,
        brief="Designer",
        description={},
    )
    db.add(job)
    db.flush()
    return Candidate(
        job_id=job.id,
        company_id=job.company_id,
        uploaded_by_id=recruiter.id,
        original_filename="CV.pdf",
        storage_path=f"{job.id}/sample.pdf",
    )


def test_save_candidate_upload(db):
    candidate = candidate_for_job(db, "acme.example")
    db.add(candidate)
    db.flush()
    db.refresh(candidate)

    assert candidate.original_filename == "CV.pdf"
    assert candidate.storage_path == f"{candidate.job_id}/sample.pdf"
    assert candidate.status == "new"
    assert candidate.created_at.tzinfo is not None


@pytest.mark.parametrize(
    ("field", "constraint"),
    [
        ("job_id", "fk_candidates_job_company"),
        ("uploaded_by_id", "fk_candidates_uploader_company"),
    ],
)
def test_candidate_rejects_cross_company_reference(db, field, constraint):
    candidate = candidate_for_job(db, "acme.example")
    other = candidate_for_job(db, "other.example")
    # Both IDs exist. Change just one to point at the other company's record.
    setattr(candidate, field, getattr(other, field))
    db.add(candidate)
    with pytest.raises(IntegrityError) as error:
        db.flush()
    assert error.value.orig.diag.constraint_name == constraint


def test_get_db_gives_a_working_session(migrated_database):
    sessions = get_db()
    session = next(sessions)  # what a route receives
    assert session.execute(text("SELECT 1")).scalar() == 1
    sessions.close()  # what FastAPI does when the request ends


def test_downgrade_removes_the_tables(migrated_database):
    command.downgrade(alembic_config, "base")
    try:
        tables = inspect(engine).get_table_names()
        assert "companies" not in tables
        assert "candidates" not in tables
    finally:
        command.upgrade(alembic_config, "head")  # put them back for other tests


def test_candidate_starts_pending_and_needs_a_profile_to_be_done(db):
    candidate = candidate_for_job(db, "demo.example")
    db.add(candidate)
    db.flush()
    assert candidate.profile_status == "pending"
    assert candidate.profile is None and candidate.profile_claim_until is None
    candidate.profile_status = "done"
    with pytest.raises(IntegrityError, match="ck_candidates_profile_state"):
        db.flush()
