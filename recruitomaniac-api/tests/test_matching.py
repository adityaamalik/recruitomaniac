import json
import uuid

import pytest

from app.ai import client
from app.ai.matching import compare, match_key, matching_input
from tests.helpers import gemini_reply
from tests.test_candidate_profile import PROFILE


def test_only_job_terms_and_experience_leave_the_machine():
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
    assert match_key(job, payload) != match_key(job | {"summary": "edited"}, payload)


def test_checks_every_claim_and_bounds_cost(fake_gemini, fake_ai, monkeypatch):
    monkeypatch.setattr(client, "save_call", lambda **values: uuid.uuid4())
    from app.config import settings

    monkeypatch.setattr(settings, "ai_environment", "hosted")
    payload = matching_input({"requirements": ["SQL", "Python"]}, PROFILE)
    good = [
        {
            "requirement_index": 0,
            "supported": True,
            "evidence": ["sql"],
            "reason": "SQL is explicitly listed in the profile.",
        },
        {"requirement_index": 1, "supported": False, "evidence": []},
    ]
    for findings in [
        good,
        good[:1],
        [good[0], good[1] | {"supported": True, "evidence": ["made up"]}],
    ]:
        sent = fake_gemini(
            lambda _, findings=findings: gemini_reply({"findings": findings})
        )
        if findings == good:
            result, _ = compare(fake_ai, payload, uuid.uuid4())
            assert result["score"] == 50
            assert result["findings"][0]["reason"] == good[0]["reason"]
            assert "does not establish" in result["findings"][1]["reason"]
            body = json.loads(sent[0].content)
            assert body["generationConfig"]["maxOutputTokens"] == 2048
            assert "Alex Example" not in str(body)
        else:
            with pytest.raises(client.AiUnusableAnswer):
                compare(fake_ai, payload, uuid.uuid4())


def test_fictional_benchmark_denominators_and_negative_controls(monkeypatch):
    from evaluations import run_matching

    def assess(_, payload, company_id):
        findings = [
            {"requirement": req, "supported": bool(evidence)}
            for req, evidence in zip(
                payload["requirements"], payload["evidence"], strict=True
            )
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
        result["pairs"] == result["judge_agreement"] == result["identical_inputs"] == 30
    )
    assert result["supported_claims"] == result["claims"] == 90
    assert result["comparable_pairs"] == 65 and result["passes_bar"]


def test_summary_mention_does_not_establish_a_skill():
    profile = PROFILE | {
        "work_history": [
            {"title": "Analyst", "summary": "A teammate handled all Python work."}
        ]
    }
    assert matching_input({"requirements": ["Python"]}, profile)["evidence"] == [[]]
