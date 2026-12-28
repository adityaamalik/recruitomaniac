import json

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.requirements import RequirementsRequest, run_requirements
from app.database import engine
from app.models import Company
from tests.helpers import local_ollama, log_in, ollama_reply
from tests.test_job_description import BRIEF, GOOD_ANSWER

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
        local_ollama(ollama_reply({"questions": []}), ollama_reply(GOOD_ANSWER))
    )
    result = run_requirements(RequirementsRequest(brief=BRIEF), fake_ai, company_id)
    assert result.status == "draft"
    assert result.description.model_dump(mode="json") == GOOD_ANSWER
    assert len(calls) == 2
    assert json.loads(calls[-1].content)["messages"][1]["content"] == BRIEF


def test_partial_answer_goes_directly_to_drafting(company_id, fake_ai, fake_ollama):
    questions = [QUESTION, "Is experience with model evaluation essential?"]
    calls = fake_ollama(
        local_ollama(ollama_reply({"questions": questions}), ollama_reply(GOOD_ANSWER))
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
    calls = fake_ollama(local_ollama(ollama_reply(GOOD_ANSWER)))
    result = run_requirements(
        RequirementsRequest(brief=AMBIGUOUS, answers=[]), fake_ai, company_id
    )
    assert result.status == "draft"
    assert len(calls) == 1
    assert json.loads(calls[0].content)["messages"][1]["content"] == AMBIGUOUS
