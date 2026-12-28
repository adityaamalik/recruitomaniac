"""The one place where the API talks to AI models.

Every AI feature calls `ask_ai()` instead of calling a model directly, so every
call is handled the same way, whichever model the recruiter picked:

- Gemini (Google's servers, paid) or a model in Ollama (this computer, free).
  The providers are in app/ai/providers/.
- temporary problems (model overloaded, a timeout) are retried, with a longer
  wait each time, and then Gemini's fallback model is tried, if one is set
- the answer is checked against the feature's format (a Pydantic model)
- every attempt is saved in the `ai_calls` table with its model, prompt version,
  tokens, cost and duration, so we always know what the AI did and what it cost

Prompts live in files in app/ai/prompts/, named "<name>.v<version>.md". To change
a prompt, add a new file with the next version instead of editing the old one.
Then each saved answer still says which prompt wrote it.
"""

import logging
import time
import uuid
from contextlib import nullcontext
from dataclasses import dataclass
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Annotated, Literal

import httpx
from fastapi import Depends, status
from google import genai
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.ai import budget
from app.ai.providers import gemini, ollama
from app.ai.providers.common import ProviderError, Reply
from app.config import settings
from app.database import engine
from app.models import AiCall

logger = logging.getLogger(__name__)

PROMPTS_FOLDER = Path(__file__).parent / "prompts"


# ---------------------------------------------------------------------------
# Errors. Routes turn them into an error answer (see app/main.py). They're plain
# Python errors, not HTTP errors, so background jobs can use them too.
# ---------------------------------------------------------------------------


class AiError(Exception):
    """The AI couldn't give an answer. `message` is safe to show to users."""

    # The HTTP status a route answers with: 503 "Service Unavailable".
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class AiUnavailable(AiError):
    """No model could be used: none set up, an error, or still failing after retries."""


class AiBudgetExceeded(AiError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS


class AiUnusableAnswer(AiError):
    """The model answered, but not in the format we asked for."""


class ModelNotAvailable(AiError):
    """The recruiter picked a model that isn't available (any more)."""

    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT  # a mistake in the request


# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------


@dataclass(frozen=True)  # frozen: can't be changed after it's created
class Prompt:
    name: str  # such as "job_description"
    version: int
    text: str

    @property
    def id(self) -> str:
        """The name saved with each call, such as "job_description.v1"."""
        return f"{self.name}.v{self.version}"


def load_prompt(name: str, version: int) -> Prompt:
    """Read app/ai/prompts/<name>.v<version>.md."""
    path = PROMPTS_FOLDER / f"{name}.v{version}.md"
    return Prompt(name=name, version=version, text=path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Models: which ones can be used, and which one to use
# ---------------------------------------------------------------------------

Provider = Literal["gemini", "ollama"]


@dataclass(frozen=True)
class AiModel:
    provider: Provider
    name: str  # such as "gemini-3.5-flash-lite" or "qwen3.5:latest"

    digest: str | None = None  # The installed Ollama artifact, when resolved.

    @property
    def recorded_name(self) -> str:
        return f"{self.name}@{self.digest}" if self.digest else self.name

    @property
    def id(self) -> str:
        """What the web app sends to pick it, such as "ollama/qwen3.5:latest"."""
        return f"{self.provider}/{self.name}"

    @property
    def is_local(self) -> bool:
        """Does it run on this computer (free), rather than on Google's servers?"""
        return self.provider == "ollama"


@dataclass
class AiClients:
    """The connections to each provider."""

    gemini: genai.Client | None  # None when GEMINI_API_KEY isn't set
    ollama: httpx.Client


@cache  # create the clients once, then reuse them for every request
def get_ai_clients() -> AiClients:
    """Give a route the AI clients. Tests replace them with fake ones."""
    return AiClients(
        gemini=gemini.make_client() if settings.ai_environment == "hosted" else None,
        ollama=ollama.make_client(),
    )


# Add `ai: AiClientsDep` to a route's parameters to get the clients.
AiClientsDep = Annotated[AiClients, Depends(get_ai_clients)]


def available_models(clients: AiClients) -> list[AiModel]:
    """The models that can be used right now: local ones first, as they're free.

    Local models are the ones installed in Ollama, if it's running. Gemini is
    listed when there's a GEMINI_API_KEY.
    """
    models = []
    if settings.ai_environment == "local":
        models = [
            AiModel("ollama", name) for name in ollama.installed_models(clients.ollama)
        ]
    if clients.gemini is not None:
        models.append(AiModel("gemini", settings.gemini_model))
    return models


def choose_model(models: list[AiModel], wanted_id: str | None) -> AiModel:
    """The model to use: the one the recruiter picked, or else the default.

    The default is DEFAULT_AI_MODEL if it's available, or else the first model
    in the list.
    """
    if not models:
        raise AiUnavailable(
            "No AI model is available. Start Ollama, "
            "or add GEMINI_API_KEY to the API's .env."
        )
    model_ids = [model.id for model in models]

    if wanted_id is not None:
        if wanted_id not in model_ids:
            raise ModelNotAvailable(
                "That AI model isn't available any more. Please pick another one."
            )
        return models[model_ids.index(wanted_id)]

    if settings.default_ai_model in model_ids:
        return models[model_ids.index(settings.default_ai_model)]
    return models[0]


# ---------------------------------------------------------------------------
# Costs
# ---------------------------------------------------------------------------


def cost_usd(model: AiModel, input_tokens: int, output_tokens: int) -> Decimal | None:
    """What a call cost in US dollars, or None if we don't know the model's price."""
    if model.is_local:
        return Decimal(0)  # it runs on this computer: nothing to pay per token
    price = settings.ai_prices.get(model.name)
    if price is None:
        logger.warning(
            "No price for %s in AI_PRICES: its cost isn't recorded", model.name
        )
        return None
    million = Decimal(1_000_000)
    return (input_tokens * price.input + output_tokens * price.output) / million


# ---------------------------------------------------------------------------
# Asking a model
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AiAnswer[Output]:
    """The model's answer, and the ID of its row in `ai_calls`.

    `[Output]` stands for the answer's type, which depends on the feature:
    AiAnswer[JobDescription] is an answer whose `output` is a JobDescription.
    """

    output: Output
    call_id: uuid.UUID


def models_to_try(model: AiModel) -> list[AiModel]:
    """The chosen model, then Gemini's fallback model if there is a different one.

    A local model has no fallback: the next one could be a paid Gemini model.
    """
    models = [model]
    fallback = settings.gemini_fallback_model
    if model.provider == "gemini" and fallback and fallback != model.name:
        models.append(AiModel("gemini", fallback))
    return models


def save_call(reservation=None, **columns) -> uuid.UUID:
    """Save one attempt in `ai_calls` and return its ID.

    It uses its own database session and saves right away, so the record is kept
    even when the route fails afterwards, and it never saves the route's changes
    by accident.
    """
    if reservation is not None:
        with Session(engine) as session, session.begin():
            row = session.get(AiCall, reservation)
            for name, value in columns.items():
                setattr(row, name, value)
            # A timeout could still have incurred a charge. Keep its reservation
            # until month end unless usage is known or the provider refused it.
            error = columns.get("error") or ""
            if columns.get("cost_usd") is not None or error[:1] == "4":
                row.reserved_usd = None
        return reservation
    call_id = uuid.uuid4()
    with Session(engine) as session:
        session.add(AiCall(id=call_id, **columns))
        session.commit()
    return call_id


def send(clients: AiClients, model: AiModel, **request) -> Reply:
    """Send one request to the model's provider."""
    if model.provider == "ollama":
        return ollama.ask(clients.ollama, model=model.name, **request)
    if clients.gemini is None:
        raise AiUnavailable(
            "The AI isn't set up yet: add GEMINI_API_KEY to the API's .env."
        )
    return gemini.ask(clients.gemini, model=model.name, **request)


def ask_ai[Output: BaseModel](
    clients: AiClients,
    model: AiModel,
    *,
    feature: str,
    prompt: Prompt,
    text: str,
    response_model: type[Output],
    max_output_tokens: int,
    company_id: uuid.UUID,
    step: str | None = None,
    thinking: bool = False,
    progress=None,
) -> AiAnswer[Output]:
    """Ask a model, and get back an answer in the format of `response_model`.

    - model: which one, from choose_model()
    - feature: what it's for, such as "job_description", to group the costs
    - prompt: the instructions the model follows (the "system instruction")
    - text: what to work on, such as the recruiter's brief
    - max_output_tokens: the most the model may write. It limits the cost of a call.
    - company_id: whose AI use this is

    `*` means every argument after `model` must be given by name.
    """
    attempt = 0

    for current_model in models_to_try(model):
        for retry in range(settings.ai_max_attempts):
            if retry > 0:
                # Wait longer each time (1s, 2s, 4s...), so a busy model can recover.
                time.sleep(settings.ai_retry_wait_seconds * 2 ** (retry - 1))
            attempt += 1

            # Everything saved about this attempt, except the outcome.
            call = {
                "company_id": company_id,
                "feature": feature,
                "provider": current_model.provider,
                "model": current_model.recorded_name,
                "prompt_version": prompt.id,
                "attempt": attempt,
            }
            if current_model.provider == "gemini" and clients.gemini is None:
                raise AiUnavailable(
                    "The AI is not set up. Add GEMINI_API_KEY to the worker or API."
                )
            if budget.scope.get() is not None:
                size = 1024 + sum(
                    len(value.encode())
                    for value in (
                        text,
                        prompt.text,
                        response_model.model_json_schema().__repr__(),
                    )
                )
                upper = cost_usd(current_model, size, max_output_tokens)
                call["reservation"] = budget.reserve(call, upper, step or feature)
            started = time.perf_counter()

            try:
                reservation = call.get("reservation")
                tracker = (
                    progress(reservation) if progress and reservation else nullcontext()
                )
                with tracker as on_chunk:
                    reply = send(
                        clients,
                        current_model,
                        instructions=prompt.text,
                        text=text,
                        response_model=response_model,
                        max_output_tokens=max_output_tokens,
                        thinking=thinking,
                        on_chunk=on_chunk,
                    )
            except ProviderError as problem:
                save_call(
                    **call,
                    succeeded=False,
                    error=problem.description,
                    duration_ms=milliseconds_since(started),
                )
                if not problem.temporary:
                    logger.error(
                        "%s refused the request: %s", current_model.id, problem
                    )
                    raise AiUnavailable(
                        "The AI is unavailable right now. Please try again."
                    ) from problem
                logger.warning(
                    "AI attempt %d with %s failed: %s",
                    attempt,
                    current_model.id,
                    problem,
                )
                continue  # try again

            # The model answered. Record the tokens it used, and what they cost.
            call |= {
                "input_tokens": reply.input_tokens,
                "output_tokens": reply.output_tokens,
                "cost_usd": cost_usd(
                    current_model, reply.input_tokens, reply.output_tokens
                ),
                "duration_ms": milliseconds_since(started),
            }

            # Check that the answer is JSON in our format. It isn't, for example,
            # when the model stopped at max_output_tokens in the middle of it.
            try:
                output = response_model.model_validate_json(reply.text)
            except ValidationError:
                error = f"unusable answer (finish reason: {reply.finish_reason})"
                save_call(**call, succeeded=False, error=error)
                # Don't log the answer itself: it can contain personal data.
                logger.error("%s gave an %s for %s", current_model.id, error, feature)
                raise AiUnusableAnswer(
                    "The AI gave an unusable answer. Please try again."
                ) from None

            call_id = save_call(**call, succeeded=True, error=None)
            return AiAnswer(output=output, call_id=call_id)

    # Every attempt with every model had a temporary problem.
    raise AiUnavailable("The AI is unavailable right now. Please try again.")


def milliseconds_since(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)
