"""Shared test setup. pytest loads this file automatically, before any test file."""

import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

# Settings are read when the app is imported, so set them before any test imports it.
# A real environment variable wins over your .env file, so tests always use these.
os.environ["SECRET_KEY"] = "test-secret-key-that-is-at-least-32-characters"
os.environ["DEMO_LOGIN_CODE"] = "0000"

# Database tests need a throwaway PostgreSQL database: they delete all its tables.
# CI provides one. On your computer, they're skipped unless you set TEST_DATABASE_URL.
# Tests never use DATABASE_URL from your .env, so they can't touch your real data.
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
if os.environ.get("CI") and not TEST_DATABASE_URL:
    # In CI, a missing database is a mistake: fail instead of skipping the tests.
    raise RuntimeError("TEST_DATABASE_URL must be set in CI.")
# Without a test database, use an address that nothing connects to.
os.environ["DATABASE_URL"] = TEST_DATABASE_URL or "postgresql://unused@localhost/unused"

# Tests never call the real Gemini (and never spend your quota): they use a fake one.
# An empty key also makes sure your real key in .env is never used.
os.environ["GEMINI_API_KEY"] = ""

# These imports must come after setting the variables above.
from app.database import engine
from app.security import create_login_token

# Alembic's settings file, in the recruitomaniac-api folder.
alembic_config = Config(Path(__file__).parent.parent / "alembic.ini")


@pytest.fixture(scope="session")  # session: run once for the whole test run
def migrated_database():
    """Start from an empty database, create all tables, and remove them at the end.

    Every test that uses the database depends on this fixture, so they are all
    skipped when there's no test database.
    """
    if not TEST_DATABASE_URL:
        pytest.skip("set TEST_DATABASE_URL to a throwaway database to run this test")

    command.downgrade(alembic_config, "base")  # clean up anything left from before
    command.upgrade(alembic_config, "head")
    yield
    command.downgrade(alembic_config, "base")


@pytest.fixture
def empty_tables(migrated_database):
    """For tests that save rows through the API: delete all rows afterwards."""
    yield
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE jobs, users, companies"))


@pytest.fixture
def auth_header():
    """Headers with a valid login token, for calling routes that need a login."""
    token = create_login_token(uuid.uuid4())
    return {"Authorization": f"Bearer {token}"}
