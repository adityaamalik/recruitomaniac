import json

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.requirements import RequirementsRequest, run_requirements
from app.database import engine
from app.models import Company
from tests.helpers import local_ollama, log_in, ollama_reply
from tests.test_job_description import BRIEF, GOOD_ANSWER

AGENT_ANSWER = {
    "restriction_wording": None,
    "description": GOOD_ANSWER,
    "inferred_requirements": [" Diagnose slow renders. ", "TypeScript", " "],
}
EXPECTED_JD = {
    **GOOD_ANSWER,
    "requirements": [*GOOD_ANSWER["requirements"], "Diagnose slow renders."],
}

AMBIGUOUS = "We need an engineer to help us with AI."
QUESTION = "What will this person build or own?"


@pytest.fixture
def company_id(empty_tables):
    log_in("owner@studio.example")
    with Session(engine) as db:
        return db.scalar(select(Company.id))


def test_clear_brief_returns_draft_without_a_recruiter_round(
    company_id, fake_ai, fake_ollama
):
    calls = fake_ollama(
        local_ollama(ollama_reply({"questions": []}), ollama_reply(AGENT_ANSWER))
    )
    result = run_requirements(RequirementsRequest(brief=BRIEF), fake_ai, company_id)
    assert result.status == "draft"
    assert result.description.model_dump(mode="json") == EXPECTED_JD
    assert len(calls) == 2
    assert json.loads(calls[-1].content)["messages"][1]["content"] == BRIEF


def test_only_confirmed_requirements_when_recruiter_limits_the_scope(
    company_id, fake_ai, fake_ollama
):
    fake_ollama(
        local_ollama(
            ollama_reply({**AGENT_ANSWER, "restriction_wording": "only requirements"})
        )
    )
    result = run_requirements(
        RequirementsRequest(
            brief="The only requirements are React and TypeScript.", answers=[]
        ),
        fake_ai,
        company_id,
    )
    assert result.description.requirements == GOOD_ANSWER["requirements"]


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("Include the skills useful for doing this work.", EXPECTED_JD["requirements"]),
        (
            "React and TypeScript are the only requirements.",
            GOOD_ANSWER["requirements"],
        ),
    ],
)
def test_role_limit_must_come_from_the_recruiter(
    company_id, fake_ai, fake_ollama, answer, expected
):
    fake_ollama(
        local_ollama(
            ollama_reply({**AGENT_ANSWER, "restriction_wording": "only requirements"})
        )
    )
    result = run_requirements(
        RequirementsRequest(
            brief=BRIEF,
            answers=[
                {"question": "Are these the only requirements?", "answer": answer}
            ],
        ),
        fake_ai,
        company_id,
    )
    assert result.description.requirements == expected


def test_partial_answer_goes_directly_to_drafting(company_id, fake_ai, fake_ollama):
    questions = [QUESTION, "Is experience with model evaluation essential?"]
    calls = fake_ollama(
        local_ollama(ollama_reply({"questions": questions}), ollama_reply(AGENT_ANSWER))
    )
    first = run_requirements(RequirementsRequest(brief=AMBIGUOUS), fake_ai, company_id)
    assert first.status == "needs_clarification" and first.questions == questions
    assert len(calls) == 1

    answered = {
        "question": first.questions[0],
        "answer": "Own a Python search service.",
    }
    last = run_requirements(
        RequirementsRequest(brief=AMBIGUOUS, answers=[answered]), fake_ai, company_id
    )
    assert last.status == "draft"
    assert len(calls) == 2
    sent = json.loads(calls[-1].content)["messages"][1]["content"]
    assert json.loads(sent) == {
        "original_brief": AMBIGUOUS,
        "recruiter_clarifications": [answered],
    }


def test_skip_generates_from_original_brief_in_one_call(
    company_id, fake_ai, fake_ollama
):
    calls = fake_ollama(local_ollama(ollama_reply(AGENT_ANSWER)))
    result = run_requirements(
        RequirementsRequest(brief=AMBIGUOUS, answers=[]), fake_ai, company_id
    )
    assert result.status == "draft"
    assert len(calls) == 1
    assert json.loads(calls[0].content)["messages"][1]["content"] == AMBIGUOUS


URL = "/recruiter/requirements/draft"


def test_recruiter_can_save_an_agent_draft_and_trace_its_calls(
    empty_tables, fake_ollama
):
    from app.models import AiCall, Job
    from tests.helpers import client

    owner = log_in("owner@studio.example")
    fake_ollama(
        local_ollama(ollama_reply({"questions": []}), ollama_reply(AGENT_ANSWER))
    )
    response = client.post(URL, headers=owner, json={"brief": BRIEF})
    assert response.status_code == 200
    draft = response.json()
    assert draft["status"] == "draft"
    with Session(engine) as db:
        assert db.scalar(select(Job.id)) is None
    saved = client.post(
        "/recruiter/jobs",
        headers=owner,
        json={
            "brief": BRIEF,
            "description": draft["description"],
            "ai_call_id": draft["ai_call_id"],
        },
    )
    assert saved.status_code == 201 and saved.json()["status"] == "draft"
    with Session(engine) as db:
        calls = db.scalars(select(AiCall)).all()
        assert {(c.feature, c.prompt_version) for c in calls} == {
            ("requirements_review", "requirements_review.v1"),
            ("job_description", "job_description.v3"),
        }
        assert all(
            str(c.job_id) == saved.json()["id"] and c.provider == "ollama"
            for c in calls
        )
        assert len({c.operation_id for c in calls}) == 1


def test_hosted_round_can_be_skipped(empty_tables, fake_gemini, monkeypatch):
    from app.config import settings
    from tests.helpers import client, gemini_reply

    monkeypatch.setattr(settings, "ai_environment", "hosted")
    replies = iter([{"questions": [QUESTION]}, AGENT_ANSWER])
    calls = fake_gemini(lambda _: gemini_reply(next(replies)))
    owner = log_in("owner@studio.example")
    first = client.post(URL, headers=owner, json={"brief": AMBIGUOUS})
    assert first.json() == {"status": "needs_clarification", "questions": [QUESTION]}
    last = client.post(URL, headers=owner, json={"brief": AMBIGUOUS, "answers": []})
    assert last.json()["description"] == EXPECTED_JD
    assert len(calls) == 2


def test_requires_recruiter_login(fake_ollama):
    from tests.helpers import client

    calls = fake_ollama(local_ollama())
    assert client.post(URL, json={"brief": BRIEF}).status_code == 401
    assert not calls


@pytest.mark.parametrize(
    "body",
    [
        {"brief": " " * 25},
        {"brief": BRIEF, "answers": [{"question": QUESTION, "answer": "  "}]},
        {"brief": BRIEF, "answers": [{"question": QUESTION, "answer": "Python"}] * 4},
    ],
)
def test_invalid_input_never_calls_the_model(body, empty_tables, fake_ollama):
    from tests.helpers import client

    calls = fake_ollama(local_ollama())
    response = client.post(URL, headers=log_in("owner@studio.example"), json=body)
    assert response.status_code == 422 and not calls


def test_invalid_model_questions_never_reach_recruiter(empty_tables, fake_ollama):
    from tests.helpers import client

    calls = fake_ollama(
        local_ollama(ollama_reply({"questions": ["A?", "B?", "C?", "D?"]}))
    )
    response = client.post(
        URL, headers=log_in("owner@studio.example"), json={"brief": AMBIGUOUS}
    )
    assert response.status_code == 503
    assert len(calls) == 1
