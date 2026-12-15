"""Tests for GET /ai/models (app/routes/ai.py). No database needed."""

from app.config import settings
from tests.helpers import client, gemini_reply, local_ollama

URL = "/ai/models"


def test_needs_a_login():
    response = client.get(URL)

    assert response.status_code == 401


def test_lists_local_models_and_gemini(auth_header, fake_gemini, fake_ollama):
    fake_gemini(lambda request: gemini_reply({}))
    fake_ollama(local_ollama(models=["qwen3.5:latest"]))

    response = client.get(URL, headers=auth_header)

    assert response.status_code == 200
    assert response.json() == {
        "models": [
            {
                "id": "ollama/qwen3.5:latest",
                "provider": "ollama",
                "name": "qwen3.5:latest",
                "local": True,
            },
            {
                "id": f"gemini/{settings.gemini_model}",
                "provider": "gemini",
                "name": settings.gemini_model,
                "local": False,
            },
        ],
        "default": "ollama/qwen3.5:latest",
    }


def test_lists_no_models_when_none_is_set_up(auth_header, fake_ai):
    # fake_ai: no Gemini key, and Ollama isn't running.
    response = client.get(URL, headers=auth_header)

    assert response.json() == {"models": [], "default": None}
