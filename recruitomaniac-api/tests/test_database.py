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
from app.models import Company, User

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


def test_get_db_gives_a_working_session(migrated_database):
    sessions = get_db()
    session = next(sessions)  # what a route receives
    assert session.execute(text("SELECT 1")).scalar() == 1
    sessions.close()  # what FastAPI does when the request ends


def test_downgrade_removes_the_tables(migrated_database):
    command.downgrade(alembic_config, "base")
    try:
        assert "companies" not in inspect(engine).get_table_names()
    finally:
        command.upgrade(alembic_config, "head")  # put them back for other tests
