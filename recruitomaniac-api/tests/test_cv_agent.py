import json
import uuid

import pytest

from app.ai import client
from app.ai.cv_agent import build_agent_profile
from tests.helpers import local_ollama, ollama_reply
from tests.test_candidate_profile import PROFILE


@pytest.mark.parametrize(
    "choices,expected_notes",
    [
        ([{"tool": "submit"}], []),
        (
            [{"tool": "read_page", "page": 2}, {"tool": "search_cv", "query": "SQL"}],
            ["Page 2: Uses SQL.", "Page 2: Uses SQL."],
        ),
        (
            [
                {"tool": "read_page", "page": -1},
                {"tool": "search_cv", "query": "missing"},
            ],
            ["Page unavailable.", "No matching passage."],
        ),
    ],
)
def test_tools_stop_and_cite_original_pages(
    choices, expected_notes, fake_ai, fake_ollama, monkeypatch
):
    monkeypatch.setattr(client, "save_call", lambda **kwargs: uuid.uuid4())
    requests = fake_ollama(
        local_ollama(*(ollama_reply(item) for item in [*choices, PROFILE]))
    )
    pages = ["Alex Example knows NoSQL.", "Uses SQL."]
    result = build_agent_profile(fake_ai, pages, uuid.uuid4())
    assert result.output.skill_pages == {"SQL": [2]}
    calls = [json.loads(r.content) for r in requests if r.method == "POST"]
    assert len(calls) == len(choices) + 1
    final_input = json.loads(calls[-1]["messages"][1]["content"])
    assert final_input["cv_pages"] == pages
    assert final_input.get("selected_passages", []) == expected_notes
    if len(choices) > 1:
        assert (
            json.loads(calls[1]["messages"][1]["content"])["observations"]
            == expected_notes[:1]
        )
