import json
import uuid

import pytest

from app.ai import client
from app.ai.candidate_profile import CandidateProfile, build_profile, profile_errors
from tests.helpers import local_ollama, ollama_reply

PROFILE = {
    "name": "Alex Example",
    "contact_email": None,
    "location": None,
    "current_title": None,
    "years_of_experience": None,
    "skills": ["SQL"],
    "work_history": [],
    "education": [],
    "languages": [],
}


def test_repairs_unsupported_skills_and_uses_only_ollama(
    fake_ai, fake_ollama, monkeypatch
):
    monkeypatch.setattr(client, "save_call", lambda **values: uuid.uuid4())
    requests = fake_ollama(
        local_ollama(ollama_reply(PROFILE | {"skills": ["Go"]}), ollama_reply(PROFILE))
    )
    pages = ["Alex Example. SQL. Works at Google."]
    assert build_profile(fake_ai, pages, uuid.uuid4()).output.skills == ["SQL"]
    first, repair = [json.loads(r.content) for r in requests if r.method == "POST"]
    assert first["model"] == "qwen3.5:latest"
    assert first["format"]["additionalProperties"] is False
    assert json.loads(first["messages"][1]["content"]) == {"cv_pages": pages}
    assert (
        "no literal evidence"
        in json.loads(repair["messages"][1]["content"])["validation_errors"][0]
    )


def test_stops_after_two_repairs(fake_ai, fake_ollama, monkeypatch):
    monkeypatch.setattr(client, "save_call", lambda **values: uuid.uuid4())
    requests = fake_ollama(
        local_ollama(
            *(ollama_reply(PROFILE | {"religion": "unrequested"}) for _ in range(3))
        )
    )
    with pytest.raises(client.AiUnusableAnswer, match="still failed validation"):
        build_profile(fake_ai, ["SQL"], uuid.uuid4())
    assert sum(r.method == "POST" for r in requests) == 3


def test_inconsistent_dates_and_experience_are_flagged():
    job = {
        "title": "Engineer",
        "company": "Example",
        "start": "2021-08",
        "end": "2021-02",
        "summary": None,
    }
    profile = CandidateProfile(
        **(PROFILE | {"years_of_experience": 20, "work_history": [job]})
    )
    errors = profile_errors(profile, ["SQL"])
    assert len(errors) == 2
    assert "ends before" in errors[0]
    assert "Years of experience" in errors[1]


def test_gaps_and_overlapping_jobs_do_not_add_experience():
    jobs = [
        {"start": start, "end": end, "company": None, "title": None, "summary": None}
        for start, end in [("2010", "2011"), ("2011", "2012"), ("2023", "2024")]
    ]
    profile = CandidateProfile(
        **(PROFILE | {"years_of_experience": 10, "work_history": jobs})
    )
    assert any("exceed" in error for error in profile_errors(profile, ["SQL"]))


def test_experience_needs_source_evidence_before_storage(
    fake_ai, fake_ollama, monkeypatch
):
    monkeypatch.setattr(client, "save_call", lambda **values: uuid.uuid4())
    base = PROFILE | {"years_of_experience": 4}
    requests = fake_ollama(
        local_ollama(
            ollama_reply(base | {"experience_evidence": "2019 - 2023"}),
            ollama_reply(base | {"experience_evidence": "3 years in reporting"}),
            ollama_reply(base | {"experience_evidence": "4 years in analytics"}),
        )
    )
    pages = ["SQL. 2019 - 2023. 3 years in reporting. 4 years in analytics."]
    result = build_profile(fake_ai, pages, uuid.uuid4())
    assert sum(r.method == "POST" for r in requests) == 3
    assert result.output.years_of_experience == 4
    assert "experience_evidence" not in result.output.model_dump()
