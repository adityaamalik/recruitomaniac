"""Opt-in live regression. Run: uv run pytest evaluations/test_jd_quality.py -vs"""

import json
import re

from app.ai.job_description import (
    AGENT_PROMPT,
    MAX_OUTPUT_TOKENS,
    JobDescription,
    RequirementsAgentDraft,
)
from app.ai.providers import ollama
from app.config import settings


def draft(brief: str, answers: list[dict[str, str]] | None = None) -> JobDescription:
    text = (
        json.dumps({"original_brief": brief, "recruiter_clarifications": answers})
        if answers
        else brief
    )
    with ollama.make_client() as client:
        reply = ollama.ask(
            client,
            model=settings.local_ai_model,
            instructions=AGENT_PROMPT.text,
            text=text,
            response_model=RequirementsAgentDraft,
            max_output_tokens=MAX_OUTPUT_TOKENS,
        )
    jd = RequirementsAgentDraft.model_validate_json(reply.text).as_description(
        [brief, *(item["answer"] for item in answers or [])]
    )
    print("Requirements:", *jd.requirements, sep="\n- ")
    print("Nice to have:", *jd.nice_to_have, sep="\n- ")
    return jd


def test_ingestion_role_expands_into_operational_capabilities():
    jd = draft(
        "Hire a data engineer in Munich to own Python and SQL ingestion pipelines, "
        "maintain Airflow DAGs, and diagnose production failures. Python and SQL "
        "are required. dbt is a plus."
    )
    required = " ".join(jd.requirements).lower()
    assert "python" in required and "sql" in required
    assert "dbt" not in required and "dbt" in " ".join(jd.nice_to_have).lower()
    # Check substance separately from bullet count: a padded list of tools fails.
    assert len(set(jd.requirements)) >= 4
    assert re.search(r"orchestrat|schedul|dependenc|workflow|dag", required)
    assert re.search(r"troubleshoot|diagnos|debug|root.cause|recover", required)


def test_clarification_preserves_an_explicitly_narrow_scope():
    jd = draft(
        "Hire a coordinator to onboard new customers.",
        [
            {
                "question": "Should Salesforce certification or SQL be essential?",
                "answer": (
                    "The only must-haves are explaining the onboarding steps to customers "
                    "and tracking handoffs. Spreadsheet experience is a bonus. "
                    "We do not require a degree."
                ),
            }
        ],
    )
    required = " ".join(jd.requirements).lower()
    assert len(jd.requirements) == 2
    assert re.search(r"onboard|setup|set.up", required)
    assert re.search(r"hand[ -]?(off|over)|transition|transfer", required)
    assert all(term not in required for term in ("salesforce", "sql", "spreadsheet"))
    assert "spreadsheet" in " ".join(jd.nice_to_have).lower()
