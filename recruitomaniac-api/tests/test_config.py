from decimal import Decimal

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


def test_secret_key_is_required(monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)

    # pytest.raises passes only if the code inside it raises this error.
    with pytest.raises(ValidationError, match="secret_key"):
        Settings(_env_file=None)


def test_secret_key_must_be_long(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "too-short")

    with pytest.raises(ValidationError, match="at least 32 characters"):
        Settings(_env_file=None)


def test_database_url_is_required(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(ValidationError, match="database_url"):
        Settings(_env_file=None)


def test_ai_prices_are_read_as_json(monkeypatch):
    # The same format as the example in .env.example.
    monkeypatch.setenv(
        "AI_PRICES", '{"gemini-3.5-flash-lite": {"input": 0.30, "output": 2.50}}'
    )

    settings = Settings(_env_file=None)

    price = settings.ai_prices["gemini-3.5-flash-lite"]
    assert price.input == Decimal("0.30")
    assert price.output == Decimal("2.50")
