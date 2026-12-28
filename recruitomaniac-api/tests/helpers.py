"""Helpers shared by several test files: logging in, and a fake Gemini and Ollama.

The fakes are real clients whose requests go to a small function of ours instead
of Google or your Ollama. So our code (building the request, reading the answer)
still runs, but nothing leaves the test, nothing is paid, and the tests work on
computers without Ollama.
"""

import json

import httpx
from fastapi.testclient import TestClient
from google import genai
from google.genai import types

from app.main import app

client = TestClient(app)


def log_in(email):
    """Log in through the API, like the web app does, and return the headers."""
    response = client.post("/auth/login", json={"email": email, "code": "0000"})
    return {"Authorization": f"Bearer {response.json()['token']}"}


def fake_gemini_client(handler, requests) -> genai.Client:
    """A Gemini client that sends every request to `handler(request)`.

    Each request is also added to the `requests` list, so tests can check them.
    """

    def record_and_answer(request):
        requests.append(request)
        response = handler(request)
        if ":streamGenerateContent" in request.url.path and response.is_success:
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                text=f"data: {response.text}\n\n",
            )
        return response

    return genai.Client(
        api_key="test-key",
        http_options=types.HttpOptions(
            httpx_client=httpx.Client(transport=httpx.MockTransport(record_and_answer)),
            retry_options=types.HttpRetryOptions(attempts=1),  # like the real one
        ),
    )


def gemini_reply(
    answer, input_tokens=1000, output_tokens=500, thinking_tokens=0, finish="STOP"
) -> httpx.Response:
    """An HTTP response shaped like Gemini's, whose text is `answer` as JSON."""
    text = answer if isinstance(answer, str) else json.dumps(answer)
    return httpx.Response(
        200,
        json={
            "candidates": [
                {
                    "content": {"role": "model", "parts": [{"text": text}]},
                    "finishReason": finish,
                }
            ],
            "usageMetadata": {
                "promptTokenCount": input_tokens,
                "candidatesTokenCount": output_tokens,
                "thoughtsTokenCount": thinking_tokens,
            },
        },
    )


def gemini_error(code, status) -> httpx.Response:
    """An error response shaped like Gemini's, such as 429 RESOURCE_EXHAUSTED."""
    body = {
        "error": {"code": code, "message": "Something went wrong", "status": status}
    }
    return httpx.Response(code, json=body)


def used_model(request) -> str:
    """Which model a request was sent to, from its address."""
    # The address ends like ".../models/gemini-3.5-flash-lite:generateContent".
    return request.url.path.split("/models/")[1].split(":")[0]


def fake_ollama_client(handler, requests) -> httpx.Client:
    """An Ollama client that sends every request to `handler(request)`.

    Each request is also added to the `requests` list, so tests can check them.
    """

    def record_and_answer(request):
        requests.append(request)
        return handler(request)

    return httpx.Client(
        base_url="http://ollama.test",
        transport=httpx.MockTransport(record_and_answer),
    )


def no_ollama(request):
    """A fake Ollama handler for a computer where Ollama isn't running."""
    raise httpx.ConnectError("connection refused", request=request)


def ollama_models(*names, capabilities=("completion",)) -> httpx.Response:
    """Ollama's answer to GET /api/tags: the installed models."""
    models = [
        {"name": name, "digest": "a" * 64, "capabilities": list(capabilities)}
        for name in names
    ]
    return httpx.Response(200, json={"models": models})


def ollama_reply(
    answer, input_tokens=1000, output_tokens=500, done_reason="stop"
) -> httpx.Response:
    """Ollama's answer to POST /api/chat, whose text is `answer` as JSON."""
    text = answer if isinstance(answer, str) else json.dumps(answer)
    return httpx.Response(
        200,
        json={
            "model": "qwen3.5:latest",
            "message": {"role": "assistant", "content": text},
            "done": True,
            "done_reason": done_reason,
            "prompt_eval_count": input_tokens,
            "eval_count": output_tokens,
        },
    )


def ollama_error(code) -> httpx.Response:
    """An error from Ollama, such as 404 for a model that isn't installed."""
    return httpx.Response(code, json={"error": "something went wrong"})


def local_ollama(*chat_replies, models=("qwen3.5:latest",)):
    """A fake Ollama handler with these models installed.

    It lists `models` for GET /api/tags, and gives `chat_replies`, one per
    request, for POST /api/chat.
    """
    remaining = list(chat_replies)

    def answer(request):
        if request.url.path == "/api/tags":
            return ollama_models(*models)
        return remaining.pop(0)

    return answer


def missing_match(description):
    """Complete assessment with insufficient evidence for every qualification."""

    def missing(field):
        return [
            {
                "requirement_index": i,
                "status": "insufficient_evidence",
                "reason": "No supporting example.",
                "evidence": [],
            }
            for i, _ in enumerate(description.get(field, []))
        ]

    return {
        "score": 0,
        "summary": "No documented overlap.",
        "findings": missing("requirements"),
        "nice_to_have": missing("nice_to_have"),
    }
