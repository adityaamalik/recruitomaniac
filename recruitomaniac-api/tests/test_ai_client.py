"""Tests for the AI harness, app/ai/client.py: retries, the fallback model,
recording every attempt, costs, and picking a model.

They call ask_ai() directly with a fake Gemini or Ollama (see tests/helpers.py).
Most need the test database, because every attempt is saved in `ai_calls`.
"""

import json
from decimal import Decimal

import httpx
import pytest
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import client as ai_client
from app.ai.client import (
    AiClients,
    AiError,
    AiModel,
    AiUnavailable,
    AiUnusableAnswer,
    ModelNotAvailable,
    Prompt,
    ask_ai,
    available_models,
    choose_model,
    cost_usd,
    load_prompt,
)
from app.config import ModelPrice, settings
from app.database import engine
from app.models import AiCall, Company
from tests.helpers import (
    fake_gemini_client,
    fake_ollama_client,
    gemini_error,
    gemini_reply,
    no_ollama,
    ollama_error,
    ollama_models,
    ollama_reply,
    used_model,
)

PROMPT = Prompt(name="greeting", version=3, text="Say hello.")
SECRET_INPUT = "Jane Doe, jane.doe@example.com, +49 170 0000000"


class Greeting(BaseModel):
    text: str


GOOD = {"text": "Hello"}

MAIN = AiModel("gemini", "main-model")
QWEN = AiModel("ollama", "qwen3.5:latest")


def busy():
    """Gemini's "too many requests" answer."""
    return gemini_error(429, "RESOURCE_EXHAUSTED")


@pytest.fixture
def company(empty_tables):
    with Session(engine) as session:
        acme = Company(name="Acme", domain="acme.de")
        session.add(acme)
        session.commit()
        return acme.id


@pytest.fixture
def prices(monkeypatch):
    """Known prices, whatever AI_PRICES says in your .env."""
    monkeypatch.setattr(
        settings,
        "ai_prices",
        {
            "main-model": ModelPrice(input=Decimal("0.30"), output=Decimal("2.50")),
            "fallback-model": ModelPrice(input=Decimal(1), output=Decimal(10)),
        },
    )


def answers(*responses):
    """A fake Gemini handler that gives these responses, one per request."""
    remaining = list(responses)

    def next_response(request):
        response = remaining.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    return next_response


def ask(company_id, *responses, model=MAIN):
    """Call ask_ai() with a fake provider that gives these responses.

    The provider is Gemini, or Ollama when `model` is a local one. Returns the
    answer (or the error it raised) and the requests sent.
    """
    requests = []
    if model.is_local:
        clients = AiClients(
            gemini=None, ollama=fake_ollama_client(answers(*responses), requests)
        )
    else:
        clients = AiClients(
            gemini=fake_gemini_client(answers(*responses), requests),
            ollama=fake_ollama_client(no_ollama, []),
        )
    try:
        result = ask_ai(
            clients,
            model,
            feature="greeting",
            prompt=PROMPT,
            text=SECRET_INPUT,
            response_model=Greeting,
            max_output_tokens=100,
            company_id=company_id,
        )
    except AiError as error:  # the tests check which error it was
        result = error
    return result, requests


def saved_calls() -> list[AiCall]:
    with Session(engine) as session:
        return list(session.scalars(select(AiCall).order_by(AiCall.attempt)))


# --- A call that works ---------------------------------------------------------


def test_returns_the_answer_and_records_the_call(company, prices):
    reply = gemini_reply(
        GOOD, input_tokens=1000, output_tokens=400, thinking_tokens=100
    )

    answer, _ = ask(company, reply)

    assert answer.output == Greeting(text="Hello")
    [call] = saved_calls()
    assert answer.call_id == call.id
    assert call.company_id == company
    assert call.feature == "greeting"
    assert call.provider == "gemini"
    assert call.model == "main-model"
    assert call.prompt_version == "greeting.v3"
    assert call.attempt == 1
    assert call.succeeded
    assert call.error is None
    assert call.input_tokens == 1000
    assert call.output_tokens == 500  # thinking is paid like output
    # (1,000 × $0.30 + 500 × $2.50) / 1 million
    assert call.cost_usd == Decimal("0.001550")
    assert call.duration_ms >= 0


def test_sends_the_prompt_and_the_output_limit(company, prices):
    _, [request] = ask(company, gemini_reply(GOOD))

    sent = json.loads(request.content)
    assert sent["generationConfig"]["maxOutputTokens"] == 100
    assert sent["systemInstruction"]["parts"][0]["text"] == "Say hello."


def test_never_records_what_was_sent_or_answered(company, prices):
    ask(company, gemini_reply({"text": SECRET_INPUT}))

    [call] = saved_calls()
    columns = {column.name: getattr(call, column.key) for column in AiCall.__table__.c}
    assert not any(SECRET_INPUT in str(value) for value in columns.values())


# --- Retries and the fallback model ---------------------------------------------


@pytest.mark.parametrize(
    "problem",
    [
        busy(),
        gemini_error(503, "UNAVAILABLE"),
        httpx.ReadTimeout("timed out"),
        httpx.ConnectError("no connection"),
    ],
)
def test_retries_temporary_problems(company, prices, problem):
    answer, requests = ask(company, problem, gemini_reply(GOOD))

    assert answer.output == Greeting(text="Hello")
    assert len(requests) == 2
    first, second = saved_calls()
    assert not first.succeeded
    assert first.input_tokens is None  # Gemini never answered
    assert second.succeeded
    assert answer.call_id == second.id


def test_records_what_went_wrong(company, prices):
    ask(company, busy(), httpx.ReadTimeout("timed out"))

    assert [call.error for call in saved_calls()] == [
        "429 RESOURCE_EXHAUSTED",
        "ReadTimeout",
    ]


@pytest.mark.parametrize(
    "mistake",
    [
        gemini_error(400, "INVALID_ARGUMENT"),
        gemini_error(403, "PERMISSION_DENIED"),  # such as a wrong key
        gemini_error(404, "NOT_FOUND"),  # such as a wrong model name
    ],
)
def test_does_not_retry_mistakes_in_our_request(company, prices, monkeypatch, mistake):
    monkeypatch.setattr(settings, "gemini_fallback_model", "fallback-model")

    error, requests = ask(company, mistake)

    assert isinstance(error, AiUnavailable)
    assert len(requests) == 1  # no retry, and no fallback either
    [call] = saved_calls()
    assert not call.succeeded


def test_gives_up_after_the_last_attempt(company, prices):
    # conftest.py sets AI_MAX_ATTEMPTS=2, and there's no fallback model.
    error, requests = ask(company, busy(), busy())

    assert isinstance(error, AiUnavailable)
    assert error.message == "The AI is unavailable right now. Please try again."
    assert len(requests) == 2
    assert [call.attempt for call in saved_calls()] == [1, 2]


def test_uses_the_fallback_model_when_the_main_one_keeps_failing(
    company, prices, monkeypatch
):
    monkeypatch.setattr(settings, "gemini_fallback_model", "fallback-model")

    answer, requests = ask(company, busy(), busy(), gemini_reply(GOOD))

    assert answer.output == Greeting(text="Hello")
    assert [used_model(request) for request in requests] == [
        "main-model",
        "main-model",
        "fallback-model",
    ]
    calls = saved_calls()
    assert [(call.model, call.attempt, call.succeeded) for call in calls] == [
        ("main-model", 1, False),
        ("main-model", 2, False),
        ("fallback-model", 3, True),
    ]
    # The fallback model's own price is used.
    assert calls[2].cost_usd == Decimal("0.006000")  # 1,000 × $1 + 500 × $10


def test_ignores_a_fallback_model_that_is_the_main_model(company, prices, monkeypatch):
    monkeypatch.setattr(settings, "gemini_fallback_model", "main-model")

    _, requests = ask(company, busy(), busy())

    assert len(requests) == 2


def test_uses_the_model_it_is_given(company, prices):
    _, [request] = ask(company, gemini_reply(GOOD), model=AiModel("gemini", "other"))

    assert used_model(request) == "other"


def test_waits_longer_before_each_retry(company, prices, monkeypatch):
    monkeypatch.setattr(settings, "ai_max_attempts", 4)
    monkeypatch.setattr(settings, "ai_retry_wait_seconds", 1.5)
    waits = []
    monkeypatch.setattr(ai_client.time, "sleep", waits.append)

    ask(company, busy(), busy(), busy(), gemini_reply(GOOD))

    assert waits == [1.5, 3.0, 6.0]  # no wait before the first attempt


# --- Answers in the wrong format ------------------------------------------------


@pytest.mark.parametrize(
    "reply, finish",
    [
        (gemini_reply("this is not JSON"), "STOP"),
        (gemini_reply({"wrong": "fields"}), "STOP"),
        (gemini_reply('{"text": "Hel', finish="MAX_TOKENS"), "MAX_TOKENS"),
    ],
)
def test_unusable_answer_is_recorded_with_its_cost(company, prices, reply, finish):
    error, requests = ask(company, reply)

    assert isinstance(error, AiUnusableAnswer)
    assert len(requests) == 1  # not retried: the answer would likely be the same
    [call] = saved_calls()
    assert not call.succeeded
    assert call.error == f"unusable answer (finish reason: {finish})"
    assert call.cost_usd > 0  # Gemini still charges for it


# --- Local models, through Ollama ------------------------------------------------


def test_local_model_answer_is_recorded_as_free(company, prices):
    reply = ollama_reply(GOOD, input_tokens=265, output_tokens=393)

    answer, _ = ask(company, reply, model=QWEN)

    assert answer.output == Greeting(text="Hello")
    [call] = saved_calls()
    assert answer.call_id == call.id
    assert call.provider == "ollama"
    assert call.model == "qwen3.5:latest"
    assert call.succeeded
    assert call.input_tokens == 265
    assert call.output_tokens == 393
    assert call.cost_usd == 0  # it runs on this computer


def test_sends_the_prompt_text_and_format_to_ollama(company, prices):
    _, [request] = ask(company, ollama_reply(GOOD), model=QWEN)

    assert request.url.path == "/api/chat"
    sent = json.loads(request.content)
    assert sent["model"] == "qwen3.5:latest"
    assert sent["messages"] == [
        {"role": "system", "content": "Say hello."},
        {"role": "user", "content": SECRET_INPUT},
    ]
    assert sent["format"] == Greeting.model_json_schema()
    assert sent["stream"] is False
    assert sent["think"] is False  # thinking made it much slower, for no gain
    assert sent["options"]["num_predict"] == 100


@pytest.mark.parametrize(
    "problem",
    [
        ollama_error(500),  # such as the model crashing
        httpx.ConnectError("connection refused"),  # Ollama isn't running
        httpx.ReadTimeout("timed out"),
    ],
)
def test_retries_temporary_ollama_problems(company, prices, problem):
    answer, requests = ask(company, problem, ollama_reply(GOOD), model=QWEN)

    assert answer.output == Greeting(text="Hello")
    assert len(requests) == 2
    assert [call.succeeded for call in saved_calls()] == [False, True]


def test_records_what_went_wrong_with_ollama(company, prices):
    ask(company, ollama_error(500), httpx.ConnectError("refused"), model=QWEN)

    assert [call.error for call in saved_calls()] == [
        "500 Internal Server Error",
        "ConnectError",
    ]


def test_does_not_retry_a_local_model_that_is_not_installed(company, prices):
    error, requests = ask(company, ollama_error(404), model=QWEN)

    assert isinstance(error, AiUnavailable)
    assert len(requests) == 1


def test_never_falls_back_from_a_local_model_to_gemini(company, prices, monkeypatch):
    # The fallback model is for Gemini only: it could cost money.
    monkeypatch.setattr(settings, "gemini_fallback_model", "fallback-model")

    error, requests = ask(company, ollama_error(500), ollama_error(500), model=QWEN)

    assert isinstance(error, AiUnavailable)
    assert len(requests) == 2
    assert {call.provider for call in saved_calls()} == {"ollama"}


@pytest.mark.parametrize(
    "reply, finish",
    [
        (ollama_reply("this is not JSON"), "stop"),
        (ollama_reply('{"text": "Hel', done_reason="length"), "length"),
    ],
)
def test_unusable_local_answer_is_recorded(company, prices, reply, finish):
    error, requests = ask(company, reply, model=QWEN)

    assert isinstance(error, AiUnusableAnswer)
    assert len(requests) == 1
    [call] = saved_calls()
    assert call.error == f"unusable answer (finish reason: {finish})"


# --- Which models can be used (no database needed) -------------------------------


def clients_with(ollama_handler, gemini=True) -> AiClients:
    return AiClients(
        gemini=fake_gemini_client(answers(), []) if gemini else None,
        ollama=fake_ollama_client(ollama_handler, []),
    )


def test_lists_local_models_first_then_gemini():
    clients = clients_with(lambda request: ollama_models("qwen3.5:latest", "llama4:8b"))

    assert [model.id for model in available_models(clients)] == [
        "ollama/llama4:8b",
        "ollama/qwen3.5:latest",
        f"gemini/{settings.gemini_model}",
    ]


def test_leaves_out_models_that_cannot_write_text():
    def installed(request):
        return httpx.Response(
            200,
            json={
                "models": [
                    {"name": "qwen3.5:latest", "capabilities": ["completion"]},
                    {"name": "qwen3-embedding:4b", "capabilities": ["embedding"]},
                    {"name": "from-older-ollama:1b"},  # doesn't say what it can do
                ]
            },
        )

    names = [model.name for model in available_models(clients_with(installed, False))]

    assert names == ["from-older-ollama:1b", "qwen3.5:latest"]


@pytest.mark.parametrize("problem", [no_ollama, lambda request: ollama_error(500)])
def test_lists_only_gemini_when_ollama_is_not_running(problem):
    models = available_models(clients_with(problem))

    assert models == [AiModel("gemini", settings.gemini_model)]


def test_lists_no_gemini_without_a_key():
    models = available_models(clients_with(no_ollama, gemini=False))

    assert models == []


def test_chooses_the_model_the_recruiter_picked():
    assert choose_model([QWEN, MAIN], wanted_id="gemini/main-model") == MAIN


def test_refuses_a_model_that_is_not_available():
    with pytest.raises(ModelNotAvailable):
        choose_model([QWEN], wanted_id="ollama/not-installed:1b")


def test_chooses_the_first_model_by_default():
    assert choose_model([QWEN, MAIN], wanted_id=None) == QWEN


def test_chooses_the_default_ai_model_setting(monkeypatch):
    monkeypatch.setattr(settings, "default_ai_model", "gemini/main-model")

    assert choose_model([QWEN, MAIN], wanted_id=None) == MAIN


def test_ignores_a_default_ai_model_that_is_not_available(monkeypatch):
    monkeypatch.setattr(settings, "default_ai_model", "ollama/uninstalled:1b")

    assert choose_model([QWEN, MAIN], wanted_id=None) == QWEN


def test_says_how_to_set_up_a_model_when_there_is_none():
    with pytest.raises(AiUnavailable, match="Start Ollama"):
        choose_model([], wanted_id=None)


# --- Costs and prompts (no database needed) -------------------------------------


def test_cost_is_worked_out_from_the_model_price(prices):
    # $0.30 per million input tokens, $2.50 per million output tokens
    assert cost_usd(MAIN, 1_000_000, 0) == Decimal("0.30")
    assert cost_usd(MAIN, 0, 1_000_000) == Decimal("2.50")
    assert cost_usd(MAIN, 2_000, 1_000) == Decimal("0.0031")


def test_cost_of_a_model_without_a_price_is_unknown(prices):
    assert cost_usd(AiModel("gemini", "unknown-model"), 1000, 500) is None


def test_local_models_cost_nothing(prices):
    assert cost_usd(QWEN, 1_000_000, 1_000_000) == 0


def test_load_prompt_reads_the_versioned_file():
    prompt = load_prompt("job_description", version=1)

    assert prompt.id == "job_description.v1"
    assert "estimated_fields" in prompt.text


def test_load_prompt_fails_for_a_missing_version():
    with pytest.raises(FileNotFoundError):
        load_prompt("job_description", version=999)
