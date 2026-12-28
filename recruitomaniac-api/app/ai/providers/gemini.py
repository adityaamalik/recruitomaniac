"""Google's Gemini, through the `google-genai` package. Paid per token."""

import httpx
from google import genai
from google.genai import errors, types
from pydantic import BaseModel

from app.ai.providers.common import ProviderError, Reply
from app.config import settings


def make_client() -> genai.Client | None:
    """The Gemini client, or None when GEMINI_API_KEY isn't set."""
    if not settings.gemini_api_key:
        return None
    return genai.Client(
        api_key=settings.gemini_api_key,
        http_options=types.HttpOptions(
            # Give up after 60 seconds (the SDK counts in milliseconds).
            timeout=60_000,
            # No retries inside the SDK: the harness retries, so it can record
            # every attempt and switch to the fallback model.
            retry_options=types.HttpRetryOptions(attempts=1),
        ),
    )


def ask(
    client: genai.Client,
    *,
    model: str,
    instructions: str,
    text: str,
    response_model: type[BaseModel],
    max_output_tokens: int,
    thinking: bool = False,
    on_chunk=None,
) -> Reply:
    """Send one request to Gemini. Raises ProviderError when it fails."""
    config = types.GenerateContentConfig(
        system_instruction=instructions,
        # Gemini must answer with JSON in the shape of `response_model`.
        response_mime_type="application/json",
        max_output_tokens=max_output_tokens,
    )
    if thinking:
        config.thinking_config = types.ThinkingConfig(
            thinking_level=types.ThinkingLevel.HIGH,
            include_thoughts=False,
        )
    # Strict models need the full JSON Schema dialect for additionalProperties.
    # Preserve the SDK's existing schema representation for other features.
    if response_model.model_config.get("extra") == "forbid":
        config.response_json_schema = response_model.model_json_schema()
    else:
        config.response_schema = response_model
    try:
        if on_chunk is None:
            response = client.models.generate_content(
                model=model, contents=text, config=config
            )
            answer = response.text or ""
            reason = finish_reason(response)
            metadata = response.usage_metadata
        else:
            pieces = []
            metadata = None
            reason = "unknown"
            for chunk in client.models.generate_content_stream(
                model=model, contents=text, config=config
            ):
                metadata = chunk.usage_metadata or metadata
                if finish_reason(chunk) != "unknown":
                    reason = finish_reason(chunk)
                if chunk.candidates and (content := chunk.candidates[0].content):
                    for part in content.parts or []:
                        if part.text and not part.thought:
                            pieces.append(part.text)
                            on_chunk(part.text, False)
            if reason == "unknown":
                raise ProviderError("Incomplete Gemini stream", temporary=True)
            answer = "".join(pieces)
    except errors.APIError as error:
        # Google answered with an error. 429 (too many requests) and 5xx (Google's
        # own problems) may work next time. Others, like a wrong key, never will.
        raise ProviderError(
            f"{error.code} {error.status}",
            temporary=error.code == 429 or error.code >= 500,
        ) from error
    except httpx.TransportError as error:
        # We couldn't reach Google, or it took too long.
        raise ProviderError(type(error).__name__, temporary=True) from error

    # Count the tokens, which is what we pay for. "Thinking" tokens are charged
    # like output, so they're added to it. `or 0`: a missing count is None.
    usage = metadata or types.GenerateContentResponseUsageMetadata()
    return Reply(
        text=answer,
        input_tokens=usage.prompt_token_count or 0,
        output_tokens=(usage.candidates_token_count or 0)
        + (usage.thoughts_token_count or 0),
        finish_reason=reason,
    )


def finish_reason(response: types.GenerateContentResponse) -> str:
    """Why Gemini stopped writing, such as "STOP" (done) or "MAX_TOKENS"."""
    if response.candidates and response.candidates[0].finish_reason:
        return response.candidates[0].finish_reason.value
    return "unknown"
