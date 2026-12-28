"""Turns a recruiter's short brief into a full job description, using AI.

The format is the `JobDescription` class below. We give it to the model as the
"response schema", so it answers with JSON in exactly this shape, and the
harness turns that JSON back into a `JobDescription` object for us.
"""

import uuid
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field

from app.ai.client import AiAnswer, AiClients, AiModel, Prompt, ask_ai, load_prompt

# ---------------------------------------------------------------------------
# The format. The model reads each `description`, so they double as instructions.
# ---------------------------------------------------------------------------


class WorkMode(StrEnum):
    on_site = "on-site"
    hybrid = "hybrid"
    remote = "remote"


class EmploymentType(StrEnum):
    full_time = "full-time"
    part_time = "part-time"
    contract = "contract"
    internship = "internship"


class Salary(BaseModel):
    minimum: int = Field(description="Lower end of the salary range, a whole number")
    maximum: int = Field(description="Upper end of the salary range, a whole number")
    currency: str = Field(description="Three-letter currency code, such as EUR or USD")
    period: Literal["year", "month", "hour"]


# The facts the model may have to estimate when the brief doesn't give them.
EstimatedField = Literal["location", "work_mode", "employment_type", "salary"]


class JobDescription(BaseModel):
    title: str = Field(description="The job title, as it would appear in a job ad")
    summary: str = Field(description="2 or 3 sentences about the role and the team")
    responsibilities: list[str] = Field(description="4 to 7 main tasks")
    requirements: list[str] = Field(description="4 to 7 must-have skills or experience")
    nice_to_have: list[str] = Field(description="2 to 4 skills that are a bonus")
    benefits: list[str] = Field(description="3 to 6 things the company offers")
    location: str = Field(description="City and country, such as 'Berlin, Germany'")
    work_mode: WorkMode
    employment_type: EmploymentType
    salary: Salary
    estimated_fields: list[EstimatedField] = Field(
        description="Every fact above that the brief did not state, so you estimated it"
    )


class JobBrief(BaseModel):
    """The recruiter's description of the role."""

    # min_length and max_length make FastAPI reject briefs that are too short to
    # work with, or long enough to be expensive, before the AI is called.
    brief: str = Field(min_length=20, max_length=4000)


class GenerateRequest(JobBrief):
    """What the web app sends to generate a job description."""

    # The AI model the recruiter picked, from GET /ai/models, such as
    # "ollama/qwen3.5:latest". Optional: without it, the default model is used.
    model: str | None = None


# ---------------------------------------------------------------------------
# Writing it, through the AI harness in app/ai/client.py.
# ---------------------------------------------------------------------------

# The instructions the model follows for every brief: app/ai/prompts/job_description.v1.md
PROMPT = load_prompt("job_description", version=1)

# A job description is usually under 1,000 tokens. The limit is much higher, so a
# long description is never cut off, but one Gemini call can never cost more than
# about 2 cents (8,000 × $2.50 per million).
MAX_OUTPUT_TOKENS = 8_000


def generate_job_description(
    clients: AiClients,
    model: AiModel,
    brief: str,
    company_id: uuid.UUID,
    *,
    prompt: Prompt = PROMPT,
) -> AiAnswer[JobDescription]:
    """Ask the model to write a job description for this brief."""
    return ask_ai(
        clients,
        model,
        feature="job_description",
        prompt=prompt,
        text=brief,
        response_model=JobDescription,
        max_output_tokens=MAX_OUTPUT_TOKENS,
        company_id=company_id,
    )
