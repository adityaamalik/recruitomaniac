"""Model-directed research with a fixed action budget and server-owned citations."""

import json
import re
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context
from pydantic import BaseModel, ConfigDict, Field

from app.ai.budget import note_validation
from app.ai.client import AiUnusableAnswer, ask_ai, load_prompt
from app.ai.evidence import (
    cv_claims,
    evidence_table,
    inventory,
    overlap,
    planning_view,
    relevant_ids,
    section_heading,
    terms,
)
from app.ai.matching import professional_sources
from app.ai.runtime import processing_model
from app.research_activity import ACTION_LIMIT, SEARCH_LIMIT
from app.validation_web import ResearchTools

PLAN = load_prompt("validation_plan", 2)
ACTION = load_prompt("validation_action", 2)
REPORT = load_prompt("validation_report", 4)
LIMIT = ACTION_LIMIT


class Plan(BaseModel):
    priorities: list[int]
    targets: list[int]


class Action(BaseModel):
    tool: Literal["search", "browse", "read", "check", "finish"]
    target: int
    query: str


class Citation(BaseModel):
    observation: int
    quote: str
    identity_quote: str


Status = Literal[
    "supported",
    "self_published",
    "not_publicly_verifiable",
    "partially_supported",
    "insufficient_evidence",
    "conflicting_evidence",
    "inaccessible",
]


class Decision(BaseModel):
    claim_id: int
    status: Status
    evidence_ids: list[int]
    reason: str = Field(min_length=1)
    question: str


class Assessment(BaseModel):
    summary: str = Field(min_length=1)
    findings: list[Decision] = Field(min_length=1)


class Finding(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    claim: str = Field(min_length=1)
    status: Status
    citations: list[Citation]
    reason: str = Field(min_length=1)
    question: str


class Report(BaseModel):
    summary: str = Field(min_length=1)
    findings: list[Finding] = Field(min_length=1)


def resolve(assessment, claims, table):
    findings = []
    for item in assessment.findings:
        if not 0 <= item.claim_id < len(claims):
            continue
        refs = []
        for index in dict.fromkeys(item.evidence_ids):
            if not 0 <= index < len(table):
                refs.append(Citation(observation=-1, quote="", identity_quote=""))
                break
            entry = table[index]
            refs.append(
                Citation(
                    observation=entry["observation"],
                    quote=entry["key"],
                    identity_quote=entry["identity"],
                )
            )
        findings.append(
            Finding(
                claim=claims[item.claim_id],
                citations=refs,
                status=item.status,
                reason=item.reason,
                question=item.question,
            )
        )
    return Report(summary=assessment.summary, findings=findings) if findings else None


class State(TypedDict, total=False):
    observations: list[dict]
    targets: list[int]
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


def checked_citations(finding, observations, name):
    """Keep the original evidence standard for each finding independently."""
    citations = []
    for ref in finding.citations:
        if not 0 <= ref.observation < len(observations):
            raise AiUnusableAnswer(
                "The source reference did not match a page the agent read."
            )
        source = observations[ref.observation]
        quote = source.get("passages", {}).get(ref.quote, normalize(ref.quote))
        text = source.get("text", "")
        if not quote or quote not in text:
            raise AiUnusableAnswer("The quotation was not found on the cited page.")
        attribution = source.get("attribution")
        identity = normalize(ref.identity_quote)
        if attribution:
            identity = attribution["name"]
        elif not identity or identity not in text:
            raise AiUnusableAnswer(
                "The identity quote was not found on the cited page."
            )
        if not name or not words(name) or not words(name) <= words(identity):
            raise AiUnusableAnswer(
                "Full name attribution could not be established from the quoted text."
            )
        if not overlap(finding.claim, quote, name):
            continue
        citations.append(
            {
                "url": source["url"],
                "quote": quote,
                "identity_quote": identity,
                "identity_url": attribution["url"] if attribution else source["url"],
                "linked": bool(attribution),
            }
        )
    if finding.citations and not citations:
        raise AiUnusableAnswer(
            "The cited text did not establish a specific connection to this claim."
        )
    if (
        finding.status
        in (
            "supported",
            "self_published",
            "partially_supported",
            "conflicting_evidence",
        )
        and not citations
    ):
        raise AiUnusableAnswer("No supporting source was cited.")
    return citations


def check_draft(report, observations, cv, name):
    verified, uncertain, corrections = {}, {}, []
    original = normalize(cv)
    for index, finding in enumerate(report.findings):
        claim = normalize(finding.claim)
        if name and words(claim) == words(name):
            continue
        if claim not in original:
            corrections.append(f"Finding {index}: copy the exact CV wording.")
            continue
        try:
            citations = checked_citations(finding, observations, name)
        except AiUnusableAnswer as error:
            corrections.append(f"Finding {index}: {error.message}")
            # Never keep a conclusion, question or attribution based on bad evidence.
            uncertain[claim] = {
                "claim": claim,
                "status": "insufficient_evidence",
                "citations": [],
                "reason": error.message,
                "question": "",
            }
        else:
            result = finding.model_dump() | {"citations": citations}
            if finding.status == "supported" and all(
                c["linked"] or c["url"].startswith("https://github.com/")
                for c in citations
            ):
                result["status"] = "self_published"
            # A work sample does not confirm unmentioned performance or scale.
            quantities = set(re.findall(r"\b[0-9]{2,}\b", claim))
            mentioned = set(
                re.findall(r"\b[0-9]{2,}\b", " ".join(c["quote"] for c in citations))
            )
            if (
                result["status"] in ("supported", "self_published")
                and quantities - mentioned
            ):
                result["status"] = "partially_supported"
                result["question"] = ""
                result["reason"] = (
                    "The cited work is related, but the excerpts do not establish all figures in the CV."
                )
            if len(citations) != len(finding.citations):
                corrections.append(f"Finding {index}: unrelated passage removed.")
                # Don't carry over an explanation based on discarded passages.
                if finding.status in (
                    "supported",
                    "self_published",
                    "partially_supported",
                ):
                    result["status"] = "partially_supported"
                    result["reason"] = (
                        "Some cited passages were unrelated. Review the remaining project evidence to confirm the scope of the contribution."
                    )
                else:
                    result["status"] = "insufficient_evidence"
                    result["citations"] = []
                    result["reason"] = (
                        "The sources could not substantiate this finding."
                    )
                result["question"] = ""
            verified[claim] = result
    if not verified and not corrections:
        corrections.append(
            "Return professional claims from the CV, not the name alone."
        )
    return verified, uncertain, corrections


def partial_report(verified, uncertain):
    # The draft summary may repeat rejected claims. Build a safe one from counts.
    findings = [
        item
        for item in (uncertain | verified).values()
        if not section_heading(item["claim"])
    ]
    if not findings:
        summary = "No proposed professional claim could be located verbatim in the CV. Review the original PDF."
    else:
        cited = sum(bool(item["citations"]) for item in findings)
        summary = (
            f"Partial review. {cited} of {len(findings)} CV claims have checked citations. "
            "Unverified citations were removed and claims missing from the original CV were omitted."
        )
    return {"summary": summary, "findings": findings}


def investigate(clients, company_id, inputs, tools: ResearchTools, progress):
    def ask(prompt, schema, data):
        return ask_ai(
            clients,
            processing_model(),
            feature="candidate_validation",
            prompt=prompt,
            text=json.dumps(
                data if schema in (Assessment, Plan) else inputs | data,
                ensure_ascii=False,
            ),
            response_model=schema,
            max_output_tokens={Assessment: 4096, Plan: 1024, Action: 512}[schema],
            company_id=company_id,
            step=prompt.name,
        )

    keywords = terms(
        " ".join(text for _, text in professional_sources(inputs["profile"]))
    )
    tools.keywords = keywords

    def plan(state):
        progress("prioritizing")
        claims = cv_claims(inputs["cv"], [])
        data = {
            "cv_targets": tools.initial,
            "job": inputs.get("job_description", {}),
            "claims": dict(enumerate(claims)),
        }
        try:
            proposal = ask(PLAN, Plan, data).output
        except AiUnusableAnswer:
            proposal = Plan(priorities=[], targets=list(tools.initial))
        priorities = list(
            dict.fromkeys(
                claims[i] for i in proposal.priorities if 0 <= i < len(claims)
            )
        )[:8]
        tools.activity.plan = priorities
        keywords.update(terms(" ".join(priorities)))
        targets = list(
            dict.fromkeys(i for i in proposal.targets if i in tools.initial)
        )[:12]
        # Pair selected project pages with any parent profile supplied in the CV.
        for i, url in tools.initial.items():
            if i not in targets and any(
                tools.initial[t].startswith(url.rstrip("/") + "/") for t in targets
            ):
                targets.append(i)
        return {"targets": targets[:15]}

    def decide(state):
        # Execute the model's ranked reads before spending more inference on discovery.
        if state["targets"]:
            return {
                "action": Action(tool="read", target=state["targets"][0], query=""),
                "targets": state["targets"][1:],
            }
        progress("planning")
        data = {
            "cv_targets": tools.initial,
            "priorities": tools.activity.plan,
            "observations": planning_view(state["observations"], keywords),
            "remaining": LIMIT - len(state["observations"]),
            "searches_remaining": max(0, SEARCH_LIMIT - tools.activity.searches),
        }
        try:
            action = ask(ACTION, Action, data).output
        except AiUnusableAnswer:
            # Never execute a truncated action. Once research has begun we
            # can still report on the observations we already collected.
            if state["observations"]:
                action = Action(tool="finish", target=0, query="")
            else:
                data["correction"] = "Return only one short action object."
                action = ask(ACTION, Action, data).output
        return {"action": action}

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
        if "text" in observation:
            observation["from_cv"] = value in tools.initial and observation[
                "url"
            ].rstrip("/") == tools.initial[value].rstrip("/")
        tools.activity.record(observation, tools.urls)
        return {"observations": [*history, observation]}

    def summarize(state):
        progress("reporting")
        name = inputs["profile"].get("name")
        claims = cv_claims(inputs["cv"], tools.activity.plan)
        pages = inventory(state["observations"], name, keywords)
        table = evidence_table(pages, name)
        data = {
            "candidate": name,
            "role": inputs.get("job_description", {}).get("title"),
            "claims": [
                {
                    "id": i,
                    "text": v,
                    "priority": v in tools.activity.plan,
                    "possible_evidence_ids": relevant_ids(v, table, name),
                }
                for i, v in enumerate(claims)
            ],
            "evidence": table,
            "unavailable": [o["error"] for o in state["observations"] if "error" in o],
        }
        verified, uncertain = {}, {}
        received_draft = False
        for attempt in range(2):
            try:
                answer = ask(REPORT, Assessment, data)
                draft = resolve(answer.output, claims, table)
            except AiUnusableAnswer:
                if attempt and not received_draft:
                    raise
                data["correction"] = (
                    "Return complete, concise JSON in the requested schema."
                )
                continue
            received_draft = True
            if draft is None:
                note_validation(answer.call_id, False)
                data["correction"] = (
                    "Select only numeric claim IDs from the supplied list."
                )
                continue
            checked, rejected, corrections = check_draft(
                draft,
                state["observations"],
                inputs["cv"],
                inputs["profile"].get("name"),
            )
            if len(draft.findings) != len(answer.output.findings):
                corrections.append("Use only supplied claim IDs.")
            note_validation(answer.call_id, not corrections)
            if (
                not corrections
                and verified.keys() <= checked.keys()
                and uncertain.keys() <= checked.keys()
            ):
                # A summary can repeat a stronger conclusion than the checked
                # findings. Rebuild it locally when a status or claim changed.
                summary = answer.output.summary
                if len(checked) != len(draft.findings) or any(
                    checked[normalize(item.claim)]["status"] != item.status
                    for item in draft.findings
                ):
                    cited = sum(bool(item["citations"]) for item in checked.values())
                    summary = (
                        f"{cited} of {len(checked)} findings have checked citations. "
                        "Review the source and limitations shown for each claim."
                    )
                return {
                    "report": {"summary": summary, "findings": list(checked.values())}
                }
            verified.update(checked)
            uncertain.update(rejected)
            data["correction"] = {
                "issues": corrections,
                "instruction": "Use only listed numeric IDs. Keep checked claims and use insufficient_evidence with evidence_ids=[] when attribution is uncertain.",
            }
        return {"report": partial_report(verified, uncertain)}

    def next_step(state):
        history = state["observations"]
        stalled = (
            not state["targets"]
            and len(history) >= 3
            and all("error" in item for item in history[-3:])
        )
        duplicates = sum(
            o.get("error", "").startswith("Already tried") for o in history[-5:]
        )
        return (
            "summarize"
            if stalled or duplicates >= 2 or len(history) >= LIMIT
            else "decide"
        )

    graph = StateGraph(State)
    graph.add_node("decide", decide)
    graph.add_node("act", act)
    graph.add_node("summarize", summarize)
    graph.add_node("plan", plan)
    graph.add_edge(START, "plan")
    graph.add_edge("plan", "decide")
    graph.add_conditional_edges(
        "decide", lambda s: "summarize" if s["action"].tool == "finish" else "act"
    )
    graph.add_conditional_edges("act", next_step)
    graph.add_edge("summarize", END)
    with tracing_context(enabled=False):
        return graph.compile().invoke(
            {"observations": []}, config={"recursion_limit": 2 * LIMIT + 10}
        )["report"]
