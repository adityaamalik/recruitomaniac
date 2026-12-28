"""Model-directed research with a fixed action budget and server-owned citations."""

import json
import re
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context
from pydantic import BaseModel, ConfigDict, Field

from app.ai.client import AiUnusableAnswer, ask_ai, load_prompt
from app.ai.matching import professional_sources
from app.ai.runtime import processing_model
from app.validation_web import ResearchTools

ACTION = load_prompt("validation_action", 1)
REPORT = load_prompt("validation_report", 1)
LIMIT = 10


class Action(BaseModel):
    tool: Literal["search", "browse", "read", "check", "finish"]
    target: int
    query: str


class Citation(BaseModel):
    observation: int
    quote: str
    identity_quote: str


class Finding(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    claim: str = Field(min_length=1)
    status: Literal[
        "supported",
        "partially_supported",
        "insufficient_evidence",
        "conflicting_evidence",
        "inaccessible",
    ]
    citations: list[Citation]
    reason: str = Field(min_length=1)
    question: str


class Report(BaseModel):
    summary: str = Field(min_length=1)
    findings: list[Finding] = Field(min_length=1)


class State(TypedDict, total=False):
    observations: list[dict]
    action: Action
    report: dict


def normalize(value):
    return " ".join(value.split())


def words(text):
    return set(re.findall(r"\w+", text.casefold()))


def professional_query(query, profile):
    # A hostile page must not be able to relay arbitrary text to a search service.
    terms = words(query)
    name = words(profile.get("name") or "")
    work = words(" ".join(text for _, text in professional_sources(profile)))
    descriptors = words(
        "publication publisher portfolio author profile work research projects github linkedin certification"
    )
    return bool(terms & (work - name)) and terms <= (work | name | descriptors)


def grounded(report, observations, cv, name):
    # Don't publish a model-generated URL or attach a quote to a different page.
    results = []
    for finding in report.findings:
        # Attribution is context for professional work, never a separate finding.
        if name and words(finding.claim) == words(name):
            continue
        if normalize(finding.claim) not in normalize(cv):
            raise AiUnusableAnswer("Copy each claim exactly from the CV.")
        citations = []
        for ref in finding.citations:
            if not 0 <= ref.observation < len(observations):
                raise AiUnusableAnswer("Use valid observation numbers.")
            source = observations[ref.observation]
            for excerpt in (ref.quote, ref.identity_quote):
                if not normalize(excerpt) or normalize(excerpt) not in source.get(
                    "text", ""
                ):
                    raise AiUnusableAnswer(
                        "Cite exact evidence and identity quotes from the same page text."
                    )
            # A matching name is necessary for attribution, but the model must
            # still establish a work connection and the recruiter reviews it.
            if (
                not name
                or not words(name)
                or not words(name) <= words(ref.identity_quote)
            ):
                raise AiUnusableAnswer(
                    "Use an identity quote containing the candidate's name or mark insufficient_evidence with no citations."
                )
            citations.append(
                {
                    "url": source["url"],
                    "quote": ref.quote,
                    "identity_quote": ref.identity_quote,
                }
            )
        if (
            finding.status
            in ("supported", "partially_supported", "conflicting_evidence")
            and not citations
        ):
            raise AiUnusableAnswer(
                "Unsupported claims require insufficient_evidence and no citations."
            )
        results.append(finding.model_dump() | {"citations": citations})
    if not results:
        raise AiUnusableAnswer("Investigate professional work, not the name alone.")
    return {"summary": report.summary, "findings": results}


def investigate(clients, company_id, inputs, tools: ResearchTools, progress):
    def ask(prompt, schema, data):
        return ask_ai(
            clients,
            processing_model(),
            feature="candidate_validation",
            prompt=prompt,
            text=json.dumps(inputs | data, ensure_ascii=False),
            response_model=schema,
            max_output_tokens=4096 if schema is Report else 256,
            company_id=company_id,
            step=prompt.name,
        ).output

    def decide(state):
        progress("planning")
        return {
            "action": ask(
                ACTION,
                Action,
                {
                    "cv_targets": tools.initial,
                    "observations": state["observations"],
                    "remaining": LIMIT - len(state["observations"]),
                },
            )
        }

    def act(state):
        action = state["action"]
        history = state["observations"]
        progress(action.tool)
        value = action.query.strip() if action.tool == "search" else action.target
        if any((obs["tool"], obs["input"]) == (action.tool, value) for obs in history):
            result = {"error": "Already tried. Finish or use another source."}
        elif action.tool == "search":
            if professional_query(value, inputs["profile"]):
                result = tools.search(value)
            else:
                result = {
                    "error": "Use the name and professional terms from the candidate profile only."
                }
        else:
            result = tools.visit(action.tool, value)
        observation = {
            "observation": len(history),
            "tool": action.tool,
            "input": value,
            **result,
        }
        return {"observations": [*history, observation]}

    def summarize(state):
        progress("reporting")
        data = {"observations": state["observations"]}
        for attempt in range(2):
            try:
                draft = ask(REPORT, Report, data)
                return {
                    "report": grounded(
                        draft,
                        state["observations"],
                        inputs["cv"],
                        inputs["profile"].get("name"),
                    )
                }
            except AiUnusableAnswer as error:
                if attempt:
                    raise
                data["correction"] = error.message

    graph = StateGraph(State)
    graph.add_node("decide", decide)
    graph.add_node("act", act)
    graph.add_node("summarize", summarize)
    graph.add_edge(START, "decide")
    graph.add_conditional_edges(
        "decide", lambda s: "summarize" if s["action"].tool == "finish" else "act"
    )
    graph.add_conditional_edges(
        "act", lambda s: "summarize" if len(s["observations"]) >= LIMIT else "decide"
    )
    graph.add_edge("summarize", END)
    with tracing_context(enabled=False):
        return graph.compile().invoke({"observations": []})["report"]
