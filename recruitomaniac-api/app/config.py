from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# The .env file sits in the recruitomaniac-api folder, one level above this file.
ENV_FILE = Path(__file__).parent.parent / ".env"


class ModelPrice(BaseModel):
    """What a model costs, in US dollars per 1 million tokens."""

    input: Decimal  # the tokens we send (prompt, brief, CV...)
    output: Decimal  # the tokens Gemini writes, including its "thinking"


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

    ai_environment: Literal["local", "hosted"] = "local"
    local_ai_model: str = "qwen3.5:latest"
    cv_profile_agent_enabled: bool = False
    candidate_worker_enabled: bool = True

    # Address of the web app. Only this site is allowed to call the API from a browser.
    frontend_url: str = "http://localhost:3000"

    # PostgreSQL connection, e.g. "postgresql://USER:PASSWORD@HOST:5432/DATABASE".
    # Required (there is no default): the server won't start without it.
    database_url: str

    # Optional until a recruiter uploads a CV. Used only by the API.
    supabase_url: str | None = None
    supabase_secret_key: SecretStr | None = None
    hosted_sourcing_enabled: bool = False
    tavily_api_key: SecretStr | None = None

    monthly_ai_budget_usd: Decimal = Field(default=Decimal("1.00"), ge=0)
    candidate_retention_days: int = Field(default=180, ge=1)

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
    # Another model to try when the main one keeps failing (for example, when it's
    # overloaded). Optional: without it, the API gives up after the main model.
    gemini_fallback_model: str | None = None

    # Where Ollama answers, to use the AI models installed on this computer (free).
    # Optional: without Ollama, only Gemini is offered.
    ollama_url: str = "http://localhost:11434"

    # The model the web app selects first, such as "ollama/qwen3.5:latest" or
    # "gemini/gemini-3.5-flash-lite". Optional: without it (or when that model
    # isn't available), the first local model is used, or else Gemini.
    default_ai_model: str | None = None

    # How many times to try each model when it has a temporary problem.
    ai_max_attempts: int = Field(default=2, ge=1)
    # Seconds to wait before trying again. The wait doubles each time: 1, 2, 4...
    ai_retry_wait_seconds: float = Field(default=1.0, ge=0)

    # What each model costs, in US dollars per 1 million tokens, to work out what
    # each AI call cost. Prices change: check https://ai.google.dev/pricing and
    # update them here, or set AI_PRICES in .env as JSON. A model missing from this
    # list still works, but its calls are saved without a cost.
    ai_prices: dict[str, ModelPrice] = {
        "gemini-3.5-flash-lite": ModelPrice(
            input=Decimal("0.30"), output=Decimal("2.50")
        ),
    }


# Create the settings once. Other files import this object:
#   from app.config import settings
settings = Settings()
