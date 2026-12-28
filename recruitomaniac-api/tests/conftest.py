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
# Upload tests inject fake storage. Ignore any Supabase credentials in .env.
os.environ["SUPABASE_URL"] = ""
os.environ["SUPABASE_SECRET_KEY"] = ""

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
# The same AI settings for everyone, whatever your .env says. No waiting between
# retries, so the tests stay fast.
os.environ["GEMINI_FALLBACK_MODEL"] = ""
# Tests never use your Ollama either: nothing answers at this address.
os.environ["OLLAMA_URL"] = "http://127.0.0.1:9"
os.environ["DEFAULT_AI_MODEL"] = ""
os.environ["AI_ENVIRONMENT"] = "local"
os.environ["CV_PROFILE_AGENT_ENABLED"] = "false"
os.environ["CANDIDATE_WORKER_ENABLED"] = "false"
os.environ["AI_MAX_ATTEMPTS"] = "2"
os.environ["AI_RETRY_WAIT_SECONDS"] = "0"

# These imports must come after setting the variables above.
from app.ai.client import AiClients, get_ai_clients
from app.database import engine
from app.main import app
from app.security import create_login_token
from tests.helpers import fake_gemini_client, fake_ollama_client, no_ollama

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
        connection.execute(
            text(
                "TRUNCATE match_feedback, reviewed_matches, sourcing_reports, cv_link_checks, applicants, openings, candidates, ai_calls, jobs, users, companies"
            )
        )


@pytest.fixture
def fake_ai():
    """Fake AI clients for the routes: no Gemini key, and Ollama isn't running.

    fake_gemini and fake_ollama (below) replace one of them with a fake that answers.
    """
    clients = AiClients(gemini=None, ollama=fake_ollama_client(no_ollama, []))
    # dependency_overrides: whenever a route asks for get_ai_clients, use ours.
    app.dependency_overrides[get_ai_clients] = lambda: clients
    yield clients
    app.dependency_overrides.clear()  # undo it after the test


@pytest.fixture
def fake_gemini(fake_ai):
    """Call fake_gemini(handler) to make the routes use a fake Gemini.

    `handler` receives each request the SDK would send to Google and returns the
    response (see tests/helpers.py). It returns a list where every request is
    recorded.
    """
    requests = []

    def use(handler):
        fake_ai.gemini = fake_gemini_client(handler, requests)
        return requests

    return use


@pytest.fixture
def fake_ollama(fake_ai):
    """Call fake_ollama(handler) to make the routes use a fake Ollama.

    Like fake_gemini, for requests to Ollama (see local_ollama in tests/helpers.py).
    """
    requests = []

    def use(handler):
        fake_ai.ollama = fake_ollama_client(handler, requests)
        return requests

    return use


@pytest.fixture
def auth_header():
    """Headers with a valid login token, for calling routes that need a login."""
    token = create_login_token(uuid.uuid4())
    return {"Authorization": f"Bearer {token}"}
