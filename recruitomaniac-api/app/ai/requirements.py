"""Route a hiring brief to one optional clarification round or a structured draft."""

import json
import uuid
from typing import Annotated, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.ai.client import AiClients, ask_ai, load_prompt
from app.ai.job_description import JobBrief, JobDescription, generate_job_description
from app.ai.runtime import processing_model

REVIEW_PROMPT = load_prompt("requirements_review", version=1)
Question = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)
]


class Clarification(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: Question
    answer: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
    ]


class RequirementsRequest(JobBrief):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    answers: list[Clarification] | None = Field(
        default=None,
        max_length=3,
        description="Omit on first review. On continuation, send only answered questions, or [] to skip all.",
    )


class BriefReview(BaseModel):
    questions: list[Question] = Field(max_length=3)


class NeedsClarification(BriefReview):
    status: Literal["needs_clarification"] = "needs_clarification"


class RequirementsDraft(BaseModel):
    status: Literal["draft"] = "draft"
    ai_call_id: uuid.UUID
    description: JobDescription


class AgentState(TypedDict, total=False):
    request: RequirementsRequest
    questions: list[str]
    draft: RequirementsDraft


def run_requirements(
    request: RequirementsRequest, clients: AiClients, company_id: uuid.UUID
) -> NeedsClarification | RequirementsDraft:
    model = processing_model()

    def review(state: AgentState):
        result = ask_ai(
            clients,
            model,
            feature="requirements_review",
            prompt=REVIEW_PROMPT,
            text=state["request"].brief,
            response_model=BriefReview,
            max_output_tokens=600,
            company_id=company_id,
        )
        return {"questions": result.output.questions}

    def draft(state: AgentState):
        request = state["request"]
        brief = request.brief
        if request.answers:
            # Keep each answer paired with its question. Unanswered questions
            # are omitted so their suggestions cannot become job requirements.
            brief = json.dumps(
                {
                    "original_brief": brief,
                    "recruiter_clarifications": [
                        item.model_dump() for item in request.answers
                    ],
                },
                ensure_ascii=False,
            )
        answer = generate_job_description(
            clients,
            model,
            brief,
            company_id,
            recruiter_statements=[
                request.brief,
                *(item.answer for item in request.answers or []),
            ],
        )
        return {
            "draft": RequirementsDraft(
                ai_call_id=answer.call_id, description=answer.output
            )
        }

    graph = StateGraph(AgentState)
    graph.add_node("review", review)
    graph.add_node("draft", draft)
    # An explicit empty list means the recruiter skipped the round. Both skip
    # and answer enter directly at draft and cannot loop back to review.
    graph.add_conditional_edges(
        START, lambda s: "review" if s["request"].answers is None else "draft"
    )
    graph.add_conditional_edges("review", lambda s: END if s["questions"] else "draft")
    graph.add_edge("draft", END)
    with tracing_context(enabled=False):
        result = graph.compile().invoke({"request": request})
    if result.get("questions"):
        return NeedsClarification(questions=result["questions"])
    return result["draft"]
