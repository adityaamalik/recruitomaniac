import pytest
from pydantic import ValidationError

from app.config import Settings


def test_default_values_are_used_when_nothing_is_set(monkeypatch):
    # monkeypatch changes environment variables for this test only.
    monkeypatch.delenv("FRONTEND_URL", raising=False)

    settings = Settings(_env_file=None)  # ignore your real .env file in this test

    assert settings.frontend_url == "http://localhost:3000"


def test_environment_variables_are_read(monkeypatch):
    monkeypatch.setenv("FRONTEND_URL", "https://recruitomaniac.example")

    settings = Settings(_env_file=None)

    assert settings.frontend_url == "https://recruitomaniac.example"


def test_supabase_url_is_required(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)

    # pytest.raises passes only if the code inside it raises this error.
    with pytest.raises(ValidationError, match="supabase_url"):
        Settings(_env_file=None)


def test_database_url_is_required(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(ValidationError, match="database_url"):
        Settings(_env_file=None)
