import json

import httpx
import pytest
from pydantic import BaseModel

from app.ai.providers import gemini, ollama
from app.ai.providers.common import ProviderError, Reply
from tests.helpers import fake_gemini_client, gemini_reply


class Output(BaseModel):
    value: int


def stream(provider, client, events):
    return provider.ask(
        client,
        model="test",
        instructions="test",
        text="test",
        response_model=Output,
        max_output_tokens=100,
        thinking=True,
        on_chunk=lambda delta, thinking: events.append((delta, thinking)),
    )


def test_local_stream_separates_activity_from_answer_and_counts_usage():
    def handler(request):
        assert json.loads(request.content)["stream"]
        return httpx.Response(
            200,
            text="\n".join(
                json.dumps(row)
                for row in [
                    {"message": {"thinking": "private"}},
                    {"message": {"content": '{"value":'}},
                    {
                        "message": {"content": "1}"},
                        "done": True,
                        "done_reason": "stop",
                        "prompt_eval_count": 20,
                        "eval_count": 30,
                    },
                ]
            ),
        )

    events = []
    with httpx.Client(
        base_url="http://test", transport=httpx.MockTransport(handler)
    ) as client:
        assert stream(ollama, client, events) == Reply('{"value":1}', 20, 30, "stop")
    assert events == [("", True), ('{"value":', False), ("1}", False)]


def test_incomplete_stream_is_retryable():
    with httpx.Client(
        base_url="http://test",
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={"message": {"content": "{"}})
        ),
    ) as client:
        with pytest.raises(ProviderError) as error:
            stream(ollama, client, [])
        assert error.value.temporary


def test_hosted_stream_skips_thought_parts():
    def handler(request):
        data = gemini_reply({"value": 1}).json()
        data["candidates"][0]["content"]["parts"].insert(
            0, {"thought": True, "text": "private"}
        )
        return httpx.Response(200, json=data)

    events = []
    with fake_gemini_client(handler, []) as client:
        reply = stream(gemini, client, events)
    assert json.loads(reply.text) == {"value": 1}
    assert events == [(reply.text, False)]
