"""Tests for POST /recruiter/job-descriptions/generate.

These never contact Google or your Ollama: `fake_gemini` and `fake_ollama` (in
conftest.py) answer instead.
Most need the test database, because every AI call is saved in `ai_calls`.
The harness itself (retries, costs...) is tested in test_ai_client.py.
"""

import json

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.job_description import MAX_OUTPUT_TOKENS, PROMPT
from app.config import settings
from app.database import engine
from app.models import AiCall
from tests.helpers import (
    client,
    gemini_error,
    gemini_reply,
    local_ollama,
    log_in,
    ollama_reply,
)

URL = "/recruiter/job-descriptions/generate"
BRIEF = "Senior React developer in Berlin, 5+ years, small fintech team, €70-85k"

# A job description in our format, as Gemini would send it.
GOOD_ANSWER = {
    "title": "Senior React Developer",
    "summary": "Join a small fintech team building our customer app.",
    "responsibilities": ["Build features in React", "Review code"],
    "requirements": ["5+ years of React", "TypeScript"],
    "nice_to_have": ["Fintech experience"],
    "benefits": ["30 days of holiday", "Learning budget"],
    "location": "Berlin, Germany",
    "work_mode": "hybrid",
    "employment_type": "full-time",
    "salary": {"minimum": 70000, "maximum": 85000, "currency": "EUR", "period": "year"},
    "estimated_fields": ["work_mode", "employment_type"],
}


def saved_calls() -> list[AiCall]:
    with Session(engine) as session:
        return list(session.scalars(select(AiCall).order_by(AiCall.attempt)))


def test_needs_a_login(fake_gemini):
    requests = fake_gemini(lambda request: gemini_reply(GOOD_ANSWER))

    response = client.post(URL, json={"brief": BRIEF})

    assert response.status_code == 401
    assert requests == []  # Gemini was never called


def test_returns_a_job_description_and_its_ai_call(fake_gemini, empty_tables):
    fake_gemini(lambda request: gemini_reply(GOOD_ANSWER))

    response = client.post(URL, json={"brief": BRIEF}, headers=log_in("jane@acme.de"))

    assert response.status_code == 200
    body = response.json()
    assert body["description"] == GOOD_ANSWER
    [call] = saved_calls()
    assert body["ai_call_id"] == str(call.id)


def test_records_the_call(fake_gemini, empty_tables):
    fake_gemini(lambda request: gemini_reply(GOOD_ANSWER))

    client.post(URL, json={"brief": BRIEF}, headers=log_in("jane@acme.de"))

    [call] = saved_calls()
    assert call.feature == "job_description"
    assert call.prompt_version == "job_description.v1"
    assert call.model == settings.gemini_model
    assert call.succeeded


def test_sends_the_brief_prompt_and_format_to_gemini(fake_gemini, empty_tables):
    requests = fake_gemini(lambda request: gemini_reply(GOOD_ANSWER))

    client.post(URL, json={"brief": BRIEF}, headers=log_in("jane@acme.de"))

    [request] = requests  # exactly one request
    assert request.url.path.endswith(f"/models/{settings.gemini_model}:generateContent")
    sent = json.loads(request.content)
    assert sent["contents"][0]["parts"][0]["text"] == BRIEF
    assert sent["systemInstruction"]["parts"][0]["text"] == PROMPT.text
    config = sent["generationConfig"]
    assert config["responseMimeType"] == "application/json"
    assert "estimated_fields" in config["responseJsonSchema"]["properties"]
    assert config["maxOutputTokens"] == MAX_OUTPUT_TOKENS


@pytest.mark.parametrize("brief", ["too short", "x" * 4001])
def test_rejects_briefs_that_are_too_short_or_too_long(
    fake_gemini, empty_tables, brief
):
    requests = fake_gemini(lambda request: gemini_reply(GOOD_ANSWER))

    response = client.post(URL, json={"brief": brief}, headers=log_in("jane@acme.de"))

    assert response.status_code == 422
    assert requests == []


def test_gemini_busy_returns_503(fake_gemini, empty_tables):
    fake_gemini(lambda request: gemini_error(429, "RESOURCE_EXHAUSTED"))

    response = client.post(URL, json={"brief": BRIEF}, headers=log_in("jane@acme.de"))

    assert response.status_code == 503
    assert response.json() == {
        "detail": "The AI is unavailable right now. Please try again."
    }


def test_gemini_taking_too_long_returns_503(fake_gemini, empty_tables):
    def too_slow(request):
        raise httpx.ReadTimeout("timed out", request=request)

    fake_gemini(too_slow)

    response = client.post(URL, json={"brief": BRIEF}, headers=log_in("jane@acme.de"))

    assert response.status_code == 503


@pytest.mark.parametrize(
    "answer",
    ["this is not JSON", {"title": "Only a title"}],  # broken JSON, missing fields
)
def test_unusable_answer_returns_503(fake_gemini, empty_tables, answer):
    fake_gemini(lambda request: gemini_reply(answer))

    response = client.post(URL, json={"brief": BRIEF}, headers=log_in("jane@acme.de"))

    assert response.status_code == 503
    assert response.json() == {
        "detail": "The AI gave an unusable answer. Please try again."
    }


def test_no_model_available_returns_503(empty_tables):
    # No fakes here: the real AI clients are used. conftest.py left the Gemini key
    # empty, and pointed OLLAMA_URL at an address where nothing answers.
    response = client.post(URL, json={"brief": BRIEF}, headers=log_in("jane@acme.de"))

    assert response.status_code == 503
    assert response.json() == {
        "detail": "No AI model is available. Start Ollama, "
        "or add GEMINI_API_KEY to the API's .env."
    }


# --- Picking a model ---------------------------------------------------------------


def test_uses_a_local_model_by_default(fake_gemini, fake_ollama, empty_tables):
    gemini_requests = fake_gemini(lambda request: gemini_reply(GOOD_ANSWER))
    fake_ollama(local_ollama(ollama_reply(GOOD_ANSWER)))

    response = client.post(URL, json={"brief": BRIEF}, headers=log_in("jane@acme.de"))

    assert response.status_code == 200
    assert response.json()["description"] == GOOD_ANSWER
    assert gemini_requests == []  # local models come first: they're free
    [call] = saved_calls()
    assert (call.provider, call.model, call.cost_usd) == ("ollama", "qwen3.5:latest", 0)


def test_sends_the_brief_prompt_and_format_to_ollama(fake_ollama, empty_tables):
    requests = fake_ollama(local_ollama(ollama_reply(GOOD_ANSWER)))

    client.post(URL, json={"brief": BRIEF}, headers=log_in("jane@acme.de"))

    chat = json.loads(requests[-1].content)
    assert chat["messages"][0] == {"role": "system", "content": PROMPT.text}
    assert chat["messages"][1] == {"role": "user", "content": BRIEF}
    assert "estimated_fields" in chat["format"]["properties"]
    assert chat["options"]["num_predict"] == MAX_OUTPUT_TOKENS


def test_uses_the_model_the_recruiter_picked(fake_gemini, fake_ollama, empty_tables):
    fake_gemini(lambda request: gemini_reply(GOOD_ANSWER))
    fake_ollama(local_ollama(models=["qwen3.5:latest"]))
    picked = f"gemini/{settings.gemini_model}"

    body = {"brief": BRIEF, "model": picked}
    response = client.post(URL, json=body, headers=log_in("jane@acme.de"))

    assert response.status_code == 200
    [call] = saved_calls()
    assert call.provider == "gemini"


def test_picking_a_model_that_is_not_available_returns_422(fake_ollama, empty_tables):
    requests = fake_ollama(local_ollama())
    body = {"brief": BRIEF, "model": "ollama/not-installed:1b"}

    response = client.post(URL, json=body, headers=log_in("jane@acme.de"))

    assert response.status_code == 422
    assert "Please pick another one" in response.json()["detail"]
    assert [request.url.path for request in requests] == ["/api/tags"]  # no chat
