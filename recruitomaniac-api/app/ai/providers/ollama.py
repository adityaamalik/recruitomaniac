"""Models that run on this computer, through Ollama (https://ollama.com). Free.

Ollama is a program that runs AI models locally and answers on
http://localhost:11434. We call its API with httpx, which FastAPI already uses,
so no extra package is needed. Its API is described at
https://github.com/ollama/ollama/blob/main/docs/api.md
"""

import json
import logging

import httpx
from pydantic import BaseModel

from app.ai.providers.common import ProviderError, Reply
from app.config import settings

logger = logging.getLogger(__name__)


def make_client() -> httpx.Client:
    """A client for Ollama's API, at OLLAMA_URL."""
    return httpx.Client(
        base_url=settings.ollama_url,
        # Local models are slower than Gemini, and the first request also loads
        # the model into memory. So wait up to 5 minutes for an answer, but only
        # 2 seconds to connect: if Ollama isn't running, we know straight away.
        timeout=httpx.Timeout(300, connect=2),
    )


def model_inventory(client: httpx.Client) -> list[dict]:
    """Ollama's installed model tags, digests and capabilities."""
    try:
        response = client.get("/api/tags", timeout=2)
        response.raise_for_status()
    except httpx.HTTPError as error:
        logger.info("Ollama isn't available (%s)", type(error).__name__)
        return []

    return response.json().get("models", [])


def installed_models(client: httpx.Client) -> list[str]:
    names = []
    for model in model_inventory(client):
        # Ollama says what each model can do. Leave out the ones that can't write
        # text, such as embedding models. (Older Ollama versions don't say, so
        # their models are all listed.)
        capabilities = model.get("capabilities")
        if capabilities is None or "completion" in capabilities:
            names.append(model["name"])  # such as "qwen3.5:latest"
    return sorted(names)


def ask(
    client: httpx.Client,
    *,
    model: str,
    instructions: str,
    text: str,
    response_model: type[BaseModel],
    max_output_tokens: int,
    thinking: bool = False,
    on_chunk=None,
) -> Reply:
    """Send one request to Ollama. Raises ProviderError when it fails."""
    request = {
        "model": model,
        "messages": [
            {"role": "system", "content": instructions},
            {"role": "user", "content": text},
        ],
        # The model must answer with JSON in the shape of `response_model`.
        "format": response_model.model_json_schema(),
        "stream": on_chunk is not None,
        "think": thinking,
        "options": {"num_predict": max_output_tokens},  # the most it may write
    }
    try:
        if on_chunk is not None:
            pieces = []
            with client.stream("POST", "/api/chat", json=request) as stream:
                stream.raise_for_status()
                for line in stream.iter_lines():
                    if not line.strip():
                        continue
                    chunk = json.loads(line)
                    if chunk.get("error"):
                        break
                    message = chunk.get("message", {})
                    delta = message.get("content") or ""
                    pieces.append(delta)
                    on_chunk(delta, bool(message.get("thinking")))
                    if chunk.get("done"):
                        return Reply(
                            "".join(pieces),
                            chunk.get("prompt_eval_count") or 0,
                            chunk.get("eval_count") or 0,
                            chunk.get("done_reason") or "unknown",
                        )
            raise ProviderError("Incomplete Ollama stream", temporary=True)
        response = client.post("/api/chat", json=request)
        response.raise_for_status()
    except json.JSONDecodeError as error:
        raise ProviderError("Invalid Ollama stream", temporary=True) from error
    except httpx.HTTPStatusError as error:
        # Ollama answered with an error, such as 404 for a model that isn't
        # installed. 5xx (for example, the model crashed) may work next time.
        code = error.response.status_code
        raise ProviderError(
            f"{code} {error.response.reason_phrase}",
            temporary=code == 429 or code >= 500,
        ) from error
    except httpx.TransportError as error:
        # Ollama isn't running, or it took too long.
        raise ProviderError(type(error).__name__, temporary=True) from error

    answer = response.json()
    return Reply(
        text=answer.get("message", {}).get("content", ""),
        # `or 0`: Ollama leaves a count out when it's 0.
        input_tokens=answer.get("prompt_eval_count") or 0,
        output_tokens=answer.get("eval_count") or 0,
        finish_reason=answer.get("done_reason") or "unknown",
    )
