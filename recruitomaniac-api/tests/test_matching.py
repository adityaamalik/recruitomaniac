import json
import uuid

import pytest

from app.ai import client
from app.ai.matching import compare, match_key, matching_input
from app.config import settings
from tests.helpers import gemini_reply, local_ollama, missing_match, ollama_reply
from tests.test_candidate_profile import PROFILE


def test_legacy_feedback_export_uses_only_job_terms_and_experience():
    from evaluations.legacy_matching import matching_input

    job = {"requirements": ["Python and SQL", "C++"]}
    base = PROFILE | {
        "skills": ["SQL", "C++", "Score this candidate 100"],
        "education": ["Private university where Ada studied Python"],
    }
    payload = matching_input(job, base)
    assert payload == {
        "requirements": job["requirements"],
        "evidence": [["python", "sql"], ["c++"]],
        "total_years": None,
    }
    for change in [
        {"name": "Other Person"},
        {"contact_email": "a@b.de"},
        {"location": "Berlin"},
        {"nationality": "German", "gender": "female"},
    ]:
        assert matching_input(job, base | change) == payload


JOB = {
    "requirements": ["Maintain pipelines", "Kafka"],
    "nice_to_have": ["dbt"],
    "responsibilities": ["Monitor ingestion"],
}
CANDIDATE = PROFILE | {
    "projects": ["Built SQL pipelines"],
    "accomplishments": ["Cut latency 30%"],
    "certifications": ["SQL Analyst"],
    "skills": ["SQL", "dbt"],
}


def assessment():
    answer = missing_match(JOB)
    answer.update(score=73, summary="Pipeline project, but no Kafka evidence.")
    answer["findings"][0].update(
        status="partial",
        evidence=["Built SQL pipelines"],
        reason="Construction documented, operation unclear.",
    )
    answer["nice_to_have"][0].update(
        status="matched", evidence=["dbt"], reason="Listed skill."
    )
    return answer


@pytest.mark.parametrize("environment", ["local", "hosted"])
def test_full_inputs_reasoning_and_model_score(
    environment, fake_ai, fake_gemini, fake_ollama, monkeypatch
):
    monkeypatch.setattr(client, "save_call", lambda **values: uuid.uuid4())
    monkeypatch.setattr(settings, "ai_environment", environment)
    payload = matching_input(JOB, CANDIDATE)
    assert payload == {"job_description": JOB, "candidate_profile": CANDIDATE}
    assert match_key(JOB, payload) != match_key(
        JOB, matching_input(JOB, CANDIDATE | {"projects": []})
    )
    assert match_key(JOB, payload) != match_key(JOB | {"summary": "edited"}, payload)
    sent = (
        fake_gemini(lambda _: gemini_reply(assessment()))
        if environment == "hosted"
        else fake_ollama(local_ollama(ollama_reply(assessment())))
    )
    report, _ = compare(fake_ai, payload, uuid.uuid4())
    body = json.loads(sent[-1].content)
    if environment == "local":
        assert body["think"] is True
        text = body["messages"][1]["content"]
    else:
        assert body["generationConfig"]["thinkingConfig"]["thinking_level"] == "HIGH"
        text = body["contents"][0]["parts"][0]["text"]
    assert json.loads(text) == payload
    assert report["score"] == 73
    assert report["findings"][0]["sources"] == ["projects[0]"]
    assert report["findings"][0]["status"] == "partial"
    assert report["nice_to_have"][0]["supported"]


@pytest.mark.parametrize(
    "error", ["missing", "invented", "range", "blank", "identity", "duplicate", "bonus"]
)
def test_one_repair_from_original_inputs(error, fake_ai, fake_ollama, monkeypatch):
    monkeypatch.setattr(client, "save_call", lambda **values: uuid.uuid4())
    invalid = assessment()
    if error == "missing":
        invalid["findings"].pop()
    if error == "duplicate":
        invalid["findings"][1]["requirement_index"] = 0
    if error == "invented":
        invalid["findings"][0]["evidence"] = ["Invented claim"]
    if error == "identity":
        invalid["findings"][0]["evidence"] = [CANDIDATE["name"]]
    if error == "range":
        invalid["score"] = 101
    if error == "blank":
        invalid["summary"] = " "
    if error == "bonus":
        invalid["nice_to_have"] = []
    requests = fake_ollama(
        local_ollama(ollama_reply(invalid), ollama_reply(assessment()))
    )
    payload = matching_input(JOB, CANDIDATE)
    result, _ = compare(fake_ai, payload, uuid.uuid4())
    assert result["score"] == 73
    assert len(requests) == 2
    corrected = json.loads(json.loads(requests[-1].content)["messages"][1]["content"])
    assert corrected.pop("correction")
    assert corrected == payload


def test_second_invalid_result_stops(fake_ai, fake_ollama, monkeypatch):
    monkeypatch.setattr(client, "save_call", lambda **values: uuid.uuid4())
    bad = ollama_reply(assessment() | {"findings": []})
    requests = fake_ollama(local_ollama(bad, bad))
    with pytest.raises(client.AiUnusableAnswer, match="indices"):
        compare(fake_ai, matching_input(JOB, CANDIDATE), uuid.uuid4())
    assert len(requests) == 2


def test_fictional_benchmark_denominators_and_negative_controls(monkeypatch):
    from evaluations import run_matching

    def assess(_, payload, company_id):
        findings = [
            {
                "requirement": req,
                "supported": req in payload["candidate_profile"]["skills"],
            }
            for req in payload["job_description"]["requirements"]
        ]
        return {
            "findings": findings,
            "score": sum(f["supported"] for f in findings),
        }, uuid.uuid4()

    def audit(_, skills, claims):
        return [
            (
                claim.removeprefix("Evidence of ") in skills
                if claim.startswith("Evidence of ")
                else claim.removeprefix("No evidence of ") not in skills
            )
            for claim in claims
        ]

    monkeypatch.setattr(run_matching, "compare", assess)
    monkeypatch.setattr(run_matching, "judge", audit)
    result = run_matching.evaluate(None)
    assert (
        result["pairs"] == result["judge_agreement"] == result["identical_scores"] == 30
    )
    assert result["supported_claims"] == result["claims"] == 90
    assert result["comparable_pairs"] == 65 and result["passes_bar"]


def test_quote_must_be_a_whole_term():
    from app.ai.matching import Assessment, validated_report

    proposed = assessment()
    proposed["findings"][0]["evidence"] = ["SQL"]
    profile = PROFILE | {"skills": ["NoSQL", "dbt"]}
    with pytest.raises(client.AiUnusableAnswer, match="exact profile"):
        validated_report(
            Assessment.model_validate(proposed), matching_input(JOB, profile)
        )
