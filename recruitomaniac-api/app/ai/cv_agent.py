"""Inspect one text CV with bounded page tools, then validate its profile."""

import json
from itertools import islice
from typing import Literal, TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context
from pydantic import BaseModel

from app.ai.budget import note_step
from app.ai.candidate_profile import (
    MAX_OUTPUT_TOKENS,
    MODEL,
    CandidateProfile,
    build_profile,
    literal_matches,
    resolve_profile_model,
    skill_pages,
)
from app.ai.client import (
    AiAnswer,
    AiClients,
    AiModel,
    AiUnusableAnswer,
    Prompt,
    ask_ai,
    load_prompt,
)

INSPECT = load_prompt("cv_inspection", 1)
EXTRACT = load_prompt("candidate_profile", 6)
MAX_LOOKUPS = 2
PAGE_PREVIEW_CHARS = 200
EXCERPT_MARGIN = 80
MAX_SEARCH_HITS = 3
INSPECTION_TOKENS = 256


class PageAction(BaseModel):
    tool: Literal["read_page", "search_cv", "submit"]
    page: int | None = None
    query: str | None = None


class CitedProfile(CandidateProfile):
    skill_pages: dict[str, list[int]]


class Inspection(TypedDict, total=False):
    observations: list[str]
    action: PageAction
    inspection_call: UUID
    answer: AiAnswer


def lookup(pages: list[str], action: PageAction) -> tuple[str, str]:
    """Return private context for the model and a content-free outcome for the audit log."""
    if action.tool == "read_page":
        if action.page and 1 <= action.page <= len(pages):
            return (
                f"Page {action.page}: {pages[action.page - 1]}",
                f"read page {action.page}",
            )
        return "Page unavailable.", "read page unavailable"
    excerpts = []
    numbers = []
    for number, page, start, end in islice(
        literal_matches(action.query or "", pages), MAX_SEARCH_HITS
    ):
        excerpt = page[max(0, start - EXCERPT_MARGIN) : end + EXCERPT_MARGIN]
        excerpts.append(f"Page {number}: {excerpt}")
        numbers.append(str(number))
    outcome = (
        "search found pages " + ", ".join(numbers)
        if numbers
        else "search found no pages"
    )
    return "\n".join(excerpts) or "No matching passage.", outcome


def build_agent_profile(
    clients: AiClients,
    pages: list[str],
    company_id: UUID,
    *,
    model: AiModel = MODEL,
    max_output_tokens: int = MAX_OUTPUT_TOKENS,
    prompt: Prompt = EXTRACT,
) -> AiAnswer[CitedProfile]:
    model = resolve_profile_model(clients, model)

    def inspect(state):
        try:
            decision = ask_ai(
                clients,
                model,
                feature="candidate_profile",
                step="inspect CV pages",
                prompt=INSPECT,
                response_model=PageAction,
                max_output_tokens=INSPECTION_TOKENS,
                text=json.dumps(
                    {
                        "previews": {
                            i: p[:PAGE_PREVIEW_CHARS] for i, p in enumerate(pages, 1)
                        },
                        "observations": state["observations"],
                    },
                    ensure_ascii=False,
                ),
                company_id=company_id,
            )
        except AiUnusableAnswer:
            # Inspection is optional. A malformed choice cannot strand a readable CV.
            return {"action": PageAction(tool="submit")}
        if decision.output.tool == "submit":
            note_step(decision.call_id, "inspect CV pages · submit")
        return {"action": decision.output, "inspection_call": decision.call_id}

    def use_tool(state):
        observation, outcome = lookup(pages, state["action"])
        note_step(state["inspection_call"], f"inspect CV pages · {outcome}")
        return {"observations": [*state["observations"], observation]}

    def submit(state):
        # The tool budget limits exploration, never how many original pages can be read.
        result = build_profile(
            clients,
            pages,
            company_id,
            model=model,
            max_output_tokens=max_output_tokens,
            prompt=prompt,
            focus=state["observations"],
        )
        profile = CitedProfile(
            **result.output.model_dump(),
            skill_pages={
                skill: skill_pages(skill, pages) for skill in result.output.skills
            },
        )
        return {"answer": AiAnswer(profile, result.call_id)}

    graph = StateGraph(Inspection)
    graph.add_node("inspect", inspect)
    graph.add_node("use_tool", use_tool)
    graph.add_node("submit", submit)
    # For one page extraction already sees the whole document in one call.
    graph.add_edge(START, "submit" if len(pages) == 1 else "inspect")
    graph.add_conditional_edges(
        "inspect", lambda s: "submit" if s["action"].tool == "submit" else "use_tool"
    )
    graph.add_conditional_edges(
        "use_tool",
        lambda s: "submit" if len(s["observations"]) >= MAX_LOOKUPS else "inspect",
    )
    graph.add_edge("submit", END)
    # Document text is private. State lives only for this invocation.
    with tracing_context(enabled=False):
        return graph.compile().invoke({"observations": []})["answer"]
