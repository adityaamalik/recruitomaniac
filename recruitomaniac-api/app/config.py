from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# The .env file sits in the recruitomaniac-api folder, one level above this file.
ENV_FILE = Path(__file__).parent.parent / ".env"


class Settings(BaseSettings):
    """All the settings the API needs, read from environment variables or .env.

    Each field matches a variable name, ignoring case:
    `frontend_url` is read from `FRONTEND_URL`.
    If a variable is missing, the default value after `=` is used.
    """

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        extra="ignore",  # don't fail on variables in .env that aren't listed here
    )

    # Address of the web app. Only this site is allowed to call the API from a browser.
    frontend_url: str = "http://localhost:3000"

    # PostgreSQL connection, e.g. "postgresql://USER:PASSWORD@HOST:5432/DATABASE".
    # Required (there is no default): the server won't start without it.
    database_url: str

    # Signs login tokens, so nobody can make or change one without it. Required.
    # Keep it secret, and make it long (at least 32 characters) with:
    #   python -c "import secrets; print(secrets.token_urlsafe(32))"
    secret_key: str = Field(min_length=32)

    # The login code for the demo. No email is sent yet: everyone types this code.
    demo_login_code: str = "0000"

    # Gemini, for the AI features. Get a key at https://aistudio.google.com/.
    # Optional: without it the API still runs, and only the AI routes return an error.
    gemini_api_key: str | None = None
    # Which Gemini model to use. Change it here when Google releases newer ones.
    gemini_model: str = "gemini-3.5-flash-lite"


# Create the settings once. Other files import this object:
#   from app.config import settings
settings = Settings()
