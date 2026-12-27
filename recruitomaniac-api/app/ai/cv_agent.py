"""Inspect one text CV with bounded page tools, then validate its profile."""

import json
import re
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context
from pydantic import BaseModel

from app.ai.candidate_profile import (
    MAX_OUTPUT_TOKENS,
    MODEL,
    CandidateProfile,
    build_profile,
    resolve_profile_model,
    skill_pages,
)
from app.ai.client import AiAnswer, AiUnusableAnswer, ask_ai, load_prompt

INSPECT = load_prompt("cv_inspection", 1)
EXTRACT = load_prompt("candidate_profile", 4)
MAX_LOOKUPS = 2


class PageAction(BaseModel):
    tool: Literal["read_page", "search_cv", "submit"]
    page: int | None = None
    query: str | None = None


class CitedProfile(CandidateProfile):
    skill_pages: dict[str, list[int]]


class Inspection(TypedDict, total=False):
    observations: list[str]
    action: PageAction
    answer: AiAnswer


def lookup(pages: list[str], action: PageAction) -> str:
    if action.tool == "read_page":
        if action.page and 1 <= action.page <= len(pages):
            return f"Page {action.page}: {pages[action.page - 1]}"
        return "Page unavailable."
    query = (action.query or "").strip().lower()
    hits = []
    if query:
        pattern = re.compile(r"(?<!\w)" + re.escape(query) + r"(?!\w)", re.IGNORECASE)
        for index, page in enumerate(pages, start=1):
            match = pattern.search(page)
            if match:
                start = match.start()
                excerpt = page[max(0, start - 80) : start + len(query) + 80]
                hits.append(f"Page {index}: {excerpt}")
                if len(hits) == 3:
                    break
    return "\n".join(hits) or "No matching passage."


def build_agent_profile(
    clients,
    pages,
    company_id,
    *,
    model=MODEL,
    max_output_tokens=MAX_OUTPUT_TOKENS,
    prompt=EXTRACT,
) -> AiAnswer[CitedProfile]:
    model = resolve_profile_model(clients, model)

    def inspect(state):
        try:
            choice = ask_ai(
                clients,
                model,
                feature="candidate_profile",
                step="inspect CV pages",
                prompt=INSPECT,
                response_model=PageAction,
                max_output_tokens=256,
                text=json.dumps(
                    {
                        "previews": {i: p[:200] for i, p in enumerate(pages, 1)},
                        "observations": state["observations"],
                    },
                    ensure_ascii=False,
                ),
                company_id=company_id,
            ).output
        except AiUnusableAnswer:
            # Inspection is optional. A malformed choice cannot strand a readable CV.
            choice = PageAction(tool="submit")
        return {"action": choice}

    def use_tool(state):
        observation = lookup(pages, state["action"])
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
