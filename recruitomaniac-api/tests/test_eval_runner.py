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


def test_feedback_export_rejects_remote_and_redirected_connections():
    from evals.export_feedback import local_engine

    for url in (
        "postgresql://user@example.com/demo",
        "postgresql://user@127.0.0.1/demo?host=example.com",
    ):
        with pytest.raises(ValueError, match="local database"):
            local_engine(url)
    assert local_engine("postgresql://user@127.0.0.1/demo").url.host == "127.0.0.1"


def test_feedback_exports_only_changed_descriptions(empty_tables):
    from sqlalchemy.orm import Session

    from app.database import engine
    from evals.export_feedback import cases
    from tests.helpers import log_in
    from tests.test_jobs import edit_job, save_job

    owner = log_in("owner@sample.example")
    job = save_job(owner).json()
    with Session(engine) as db:
        assert list(cases(db)) == []
    assert edit_job(owner, job, title="Revised role").status_code == 200
    with Session(engine) as db:
        (result,) = cases(db)
        assert result["reference"]["title"] == "Revised role"
