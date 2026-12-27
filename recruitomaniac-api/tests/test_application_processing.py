import json
import time
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import cv_storage, profile_worker
from app.ai import client as ai
from app.config import settings
from app.database import engine
from app.main import app
from app.models import AiCall, Candidate
from tests.helpers import gemini_reply, local_ollama, log_in, ollama_reply
from tests.test_applications import store, submit  # noqa: F401
from tests.test_candidate_profile import PROFILE
from tests.test_cv_text import NAME, SKILLS, make_pdf
from tests.test_openings import publish, ready_job


@pytest.mark.parametrize("agent", [False, True])
@pytest.mark.parametrize("environment", ["local", "hosted"])
def test_application_is_processed_by_api_lifecycle(
    store,  # noqa: F811
    monkeypatch,
    fake_ai,
    fake_ollama,
    fake_gemini,
    environment,
    agent,
):
    from contextlib import nullcontext

    monkeypatch.setattr(settings, "ai_environment", environment)
    monkeypatch.setattr(settings, "candidate_worker_enabled", True)
    monkeypatch.setattr(profile_worker, "get_ai_clients", lambda: fake_ai)
    monkeypatch.setattr(cv_storage, "open_cv_storage", lambda: nullcontext(store))
    owner = log_in("owner@sample.example")
    job = ready_job(owner)
    opening = publish(owner, job, ["willing_to_relocate"]).json()["id"]
    findings = {
        "findings": [
            {"requirement_index": i, "supported": False, "evidence": []}
            for i in range(len(job["description"]["requirements"]))
        ]
    }
    monkeypatch.setattr(settings, "cv_profile_agent_enabled", agent)
    outputs = ([{"tool": "submit"}] if agent else []) + [PROFILE, findings]
    repair_expected = environment == "local" and agent
    if repair_expected:
        # Simulate a completed provider call that omitted the required findings.
        outputs.insert(-1, {"findings": []})
    if environment == "local":
        requests = fake_ollama(local_ollama(*(ollama_reply(item) for item in outputs)))
        remote = fake_gemini(lambda _: pytest.fail("Local processing contacted Gemini"))
    else:
        replies = iter(gemini_reply(item) for item in outputs)
        requests = fake_gemini(lambda _: next(replies))
        remote = fake_ollama(
            lambda _: pytest.fail("Hosted processing contacted Ollama")
        )

    candidate_id = uuid.uuid4()
    with TestClient(app):
        assert (
            submit(
                opening, submission=candidate_id, document=make_pdf(NAME, SKILLS)
            ).status_code
            == 204
        )
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            with Session(engine) as db:
                row = db.get(Candidate, candidate_id)
                if row.match_status == "done":
                    assert (
                        row.profile_status == "done" and row.match_result["score"] == 0
                    )
                    calls = db.scalars(
                        select(AiCall).where(AiCall.candidate_id == row.id)
                    ).all()
                    assert {c.provider for c in calls} == {
                        "ollama" if environment == "local" else "gemini"
                    }
                    if repair_expected:
                        match_calls = {
                            c.step: c for c in calls if c.feature == "candidate_match"
                        }
                        assert (
                            match_calls["candidate_match"].validation
                            == "needs correction"
                        )
                        repair = match_calls["repair match"]
                        assert (
                            repair.validation == "passed"
                            and row.match_call_id == repair.id
                        )
                    if agent:
                        assert row.profile["skill_pages"] == {"SQL": [2]}
                        assert any(c.step == "inspect CV pages · submit" for c in calls)
                    break
            time.sleep(0.05)
        else:
            pytest.fail("The application did not finish in the background.")
    assert len([r for r in requests if r.method == "POST"]) == len(outputs)
    if environment == "hosted":
        profile_request = json.loads(requests[-2].content)
        schema = profile_request["generationConfig"]["responseJsonSchema"]
        assert "responseSchema" in json.loads(requests[-1].content)["generationConfig"]
        assert schema["additionalProperties"] is False
        assert schema["$defs"]["Employment"]["additionalProperties"] is False
    assert remote == []


def test_local_runtime_ignores_configured_gemini_key(monkeypatch):
    monkeypatch.setattr(settings, "ai_environment", "local")
    monkeypatch.setattr(settings, "gemini_api_key", "fictional-key")
    monkeypatch.setattr(
        ai.gemini,
        "make_client",
        lambda: pytest.fail("Gemini must stay disabled locally"),
    )
    ai.get_ai_clients.cache_clear()
    try:
        clients = ai.get_ai_clients()
        assert clients.gemini is None
        clients.ollama.close()
    finally:
        ai.get_ai_clients.cache_clear()


def test_hosted_model_menu_never_probes_local_ollama(
    monkeypatch, fake_ai, fake_gemini, fake_ollama
):
    monkeypatch.setattr(settings, "ai_environment", "hosted")
    fake_gemini(lambda _: gemini_reply({}))
    local_requests = fake_ollama(
        lambda _: pytest.fail("Hosted model menu contacted Ollama")
    )
    assert [model.provider for model in ai.available_models(fake_ai)] == ["gemini"]
    assert local_requests == []
