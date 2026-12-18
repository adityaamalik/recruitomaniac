import json
from decimal import Decimal

import pytest

from app.ai import client
from app.ai.matching import Assessment
from app.ai.providers.common import Reply
from evals.run import meter, save


def test_budget_blocks_remote_before_send_and_counts_local(monkeypatch):
    sent = []

    def answer(*args, **kw):
        sent.append(args[1])
        return Reply("{}", 10, 20, "stop")

    monkeypatch.setattr(client, "send", answer)
    request = {
        "instructions": "test",
        "text": "fictional",
        "response_model": Assessment,
        "max_output_tokens": 100,
    }
    with meter(Decimal(0)) as usage:
        with pytest.raises(RuntimeError, match="budget"):
            client.send(
                None, client.AiModel("gemini", "gemini-3.5-flash-lite"), **request
            )
        client.send(None, client.AiModel("ollama", "test"), **request)
        assert usage["calls"] == len(sent) == 1 and usage["estimated_usd"] == 0


def test_results_include_previous_delta(tmp_path):
    result = {
        "suite": "matching",
        "model": "ollama/test",
        "prompt": "candidate_match.v1",
        "scores": {"ordered_pairs": 11},
        "calls": 12,
        "estimated_usd": 0,
        "seconds": 10,
    }
    save(result, tmp_path)
    result["scores"]["ordered_pairs"] = 13
    path = save(result, tmp_path)
    assert json.loads(path.read_text()) == result
    assert "| ordered_pairs | 13 | +2 |" in path.with_suffix(".md").read_text()
