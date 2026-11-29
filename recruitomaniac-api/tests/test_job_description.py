"""Tests for POST /recruiter/job-descriptions/generate.

These never contact Google. `fake_gemini` gives the route a real Gemini client
whose requests go to a small function of ours instead of the internet, so the
SDK's own code (building the request, reading the answer) still runs.
"""

import json

import httpx
import pytest
from fastapi.testclient import TestClient
from google import genai
from google.genai import types

from app.ai.job_description import get_gemini_client
from app.config import settings
from app.main import app

client = TestClient(app)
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


def gemini_reply(answer) -> httpx.Response:
    """An HTTP response shaped like Gemini's, whose text is `answer` as JSON."""
    text = answer if isinstance(answer, str) else json.dumps(answer)
    return httpx.Response(
        200,
        json={
            "candidates": [
                {
                    "content": {"role": "model", "parts": [{"text": text}]},
                    "finishReason": "STOP",
                }
            ]
        },
    )


@pytest.fixture
def fake_gemini():
    """Call fake_gemini(handler) to make the route use a fake Gemini.

    `handler` receives each request the SDK would send to Google and returns the
    response. The fixture returns a list where every request is recorded.
    """
    requests = []

    def use(handler):
        def record_and_answer(request):
            requests.append(request)
            return handler(request)

        fake_client = genai.Client(
            api_key="test-key",
            http_options=types.HttpOptions(
                httpx_client=httpx.Client(
                    transport=httpx.MockTransport(record_and_answer)
                ),
                retry_options=types.HttpRetryOptions(attempts=1),  # no retries in tests
            ),
        )
        # dependency_overrides: whenever a route asks for get_gemini_client, use ours.
        app.dependency_overrides[get_gemini_client] = lambda: fake_client
        return requests

    yield use
    app.dependency_overrides.clear()  # undo it after the test


def test_needs_a_login(fake_gemini):
    requests = fake_gemini(lambda request: gemini_reply(GOOD_ANSWER))

    response = client.post(URL, json={"brief": BRIEF})

    assert response.status_code == 401
    assert requests == []  # Gemini was never called


def test_returns_a_job_description(fake_gemini, auth_header):
    fake_gemini(lambda request: gemini_reply(GOOD_ANSWER))

    response = client.post(URL, json={"brief": BRIEF}, headers=auth_header)

    assert response.status_code == 200
    assert response.json() == GOOD_ANSWER


def test_sends_the_brief_rules_and_format_to_gemini(fake_gemini, auth_header):
    requests = fake_gemini(lambda request: gemini_reply(GOOD_ANSWER))

    client.post(URL, json={"brief": BRIEF}, headers=auth_header)

    [request] = requests  # exactly one request
    assert request.url.path.endswith(f"/models/{settings.gemini_model}:generateContent")
    sent = json.loads(request.content)
    assert sent["contents"][0]["parts"][0]["text"] == BRIEF
    assert "estimated_fields" in sent["systemInstruction"]["parts"][0]["text"]
    assert sent["generationConfig"]["responseMimeType"] == "application/json"
    assert (
        "estimated_fields" in sent["generationConfig"]["responseSchema"]["properties"]
    )


@pytest.mark.parametrize("brief", ["too short", "x" * 4001])
def test_rejects_briefs_that_are_too_short_or_too_long(fake_gemini, auth_header, brief):
    requests = fake_gemini(lambda request: gemini_reply(GOOD_ANSWER))

    response = client.post(URL, json={"brief": brief}, headers=auth_header)

    assert response.status_code == 422
    assert requests == []


def test_gemini_error_returns_503(fake_gemini, auth_header):
    busy = {
        "error": {
            "code": 429,
            "message": "Resource exhausted",
            "status": "RESOURCE_EXHAUSTED",
        }
    }
    fake_gemini(lambda request: httpx.Response(429, json=busy))

    response = client.post(URL, json={"brief": BRIEF}, headers=auth_header)

    assert response.status_code == 503
    assert response.json() == {
        "detail": "The AI is unavailable right now. Please try again."
    }


def test_gemini_taking_too_long_returns_503(fake_gemini, auth_header):
    def too_slow(request):
        raise httpx.ReadTimeout("timed out", request=request)

    fake_gemini(too_slow)

    response = client.post(URL, json={"brief": BRIEF}, headers=auth_header)

    assert response.status_code == 503


@pytest.mark.parametrize(
    "answer",
    ["this is not JSON", {"title": "Only a title"}],  # broken JSON, missing fields
)
def test_unusable_answer_returns_503(fake_gemini, auth_header, answer):
    fake_gemini(lambda request: gemini_reply(answer))

    response = client.post(URL, json={"brief": BRIEF}, headers=auth_header)

    assert response.status_code == 503
    assert response.json() == {
        "detail": "The AI gave an unusable answer. Please try again."
    }


def test_missing_api_key_returns_503(auth_header):
    # No fake here: the real get_gemini_client runs, and conftest.py left the key empty.
    response = client.post(URL, json={"brief": BRIEF}, headers=auth_header)

    assert response.status_code == 503
    assert "GEMINI_API_KEY" in response.json()["detail"]
