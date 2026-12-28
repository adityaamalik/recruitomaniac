"""Assess a complete stored profile against the job chosen by the worker."""

import hashlib
import json
import re
import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic_core import from_json

from app.ai.budget import note_validation
from app.ai.client import AiClients, AiUnusableAnswer, ask_ai, load_prompt
from app.ai.live_match import track_match
from app.ai.runtime import processing_model

PROMPT = load_prompt("candidate_match", version=3)


def matching_input(description: dict, profile: dict) -> dict:
    return {"job_description": description, "candidate_profile": profile}


def match_key(description: dict, payload: dict) -> str:
    values = [
        description,
        payload["candidate_profile"],
        PROMPT.id,
        processing_model().id,
    ]
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


class Finding(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    requirement_index: int = Field(ge=0)
    status: Literal["matched", "partial", "insufficient_evidence"]
    evidence: list[str]
    reason: str = Field(min_length=1)


class Assessment(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    findings: list[Finding]
    nice_to_have: list[Finding]
    score: int = Field(ge=0, le=100, strict=True)
    summary: str = Field(min_length=1)


def compare(
    clients: AiClients,
    payload: dict,
    company_id: uuid.UUID,
    *,
    model=None,
    prompt=PROMPT,
):
    # The repeated job prefix precedes candidate evidence for Gemini's implicit
    # context cache. Short descriptions may fall below the provider's threshold.
    model = model or processing_model()

    def progress(call_id):
        job = payload["job_description"]
        total = len(job.get("requirements", [])) + len(job.get("nice_to_have", []))
        return track_match(call_id, total, lambda text: preview_items(text, payload))

    def assess(inputs, step):
        answer = ask_ai(
            clients,
            model,
            feature="candidate_match",
            prompt=prompt,
            text=json.dumps(inputs),
            response_model=Assessment,
            max_output_tokens=8192,
            thinking=True,
            progress=progress,
            company_id=company_id,
            step=step,
        )
        try:
            result = validated_report(answer.output, payload)
        except AiUnusableAnswer:
            note_validation(answer.call_id, False)
            raise
        note_validation(answer.call_id, True)
        return result, answer.call_id

    try:
        return assess(payload, "candidate_match")
    except AiUnusableAnswer as error:
        # Regenerate from the original inputs and a service-owned
        # correction. Never use a rejected model citation as evidence.
        return assess(payload | {"correction": str(error)}, "repair match")


def professional_sources(profile: dict):
    """Resolve quotes locally so a model cannot invent field paths."""
    for field in (
        "skills",
        "education",
        "languages",
        "projects",
        "certifications",
        "accomplishments",
    ):
        for i, text in enumerate(profile.get(field, [])):
            yield f"{field}[{i}]", text
    for field in ("current_title", "years_of_experience"):
        if profile.get(field) is not None:
            yield field, str(profile[field])
    for i, job in enumerate(profile.get("work_history", [])):
        for field in ("title", "company", "start", "end", "summary"):
            if job.get(field):
                yield f"work_history[{i}].{field}", job[field]


def finding_verifier(payload: dict):
    job = payload["job_description"]
    sources = [
        (path, " ".join(text.casefold().split()))
        for path, text in professional_sources(payload["candidate_profile"])
    ]

    def verify(field: str, findings: list[Finding], *, preview=False) -> list[dict]:
        requirements = job.get(field, [])
        ordered = sorted(findings, key=lambda finding: finding.requirement_index)
        expected = len(ordered) if preview else len(requirements)
        if expected > len(requirements) or [
            f.requirement_index for f in ordered
        ] != list(range(expected)):
            raise AiUnusableAnswer(
                f"Return one finding per {field} entry using indices 0 through {len(requirements) - 1}."
                if requirements
                else f"Return an empty list for {field}."
            )
        points = []
        for index, finding in enumerate(ordered):
            citations = []
            if finding.status != "insufficient_evidence" and not finding.evidence:
                raise AiUnusableAnswer(
                    f"Include supporting evidence for {field}[{index}]."
                )
            for quote in finding.evidence:
                normalized = " ".join(quote.casefold().split())
                # Substrings such as SQL in NoSQL cannot substantiate a quote.
                pattern = re.compile(r"(?<!\w)" + re.escape(normalized) + r"(?!\w)")
                source = next(
                    (
                        path
                        for path, text in sources
                        if normalized and pattern.search(text)
                    ),
                    None,
                )
                if source is None:
                    raise AiUnusableAnswer(
                        f"Quote exact profile text for {field}[{index}] or mark insufficient_evidence with []."
                    )
                citations.append(source)
            points.append(
                {
                    **finding.model_dump(exclude={"requirement_index"}),
                    "requirement": requirements[index],
                    "supported": finding.status == "matched",
                    "sources": citations,
                }
            )
        return points

    return verify


def preview_items(text: str, payload: dict) -> list[dict]:
    """Only show a contiguous prefix of findings that pass final citation checks."""
    verify = finding_verifier(payload)
    items = []
    try:
        # A provider chunk can include the beginning of the next finding.
        data = from_json(text[: text.rindex("}") + 1], allow_partial=True)
        if not isinstance(data, dict):
            return []
        for key, field in (
            ("findings", "requirements"),
            ("nice_to_have", "nice_to_have"),
        ):
            raw = data.get(key, [])
            if not isinstance(raw, list):
                break
            findings = [Finding.model_validate(item) for item in raw]
            for point in verify(field, findings, preview=True):
                items.append(
                    {key: point[key] for key in ("requirement", "status", "reason")}
                )
    except (ValueError, AiUnusableAnswer):
        # The complete response alone determines whether a repair is needed.
        pass
    return items


def validated_report(assessment: Assessment, payload: dict) -> dict:
    verify = finding_verifier(payload)
    return {
        "score": assessment.score,
        "summary": assessment.summary,
        "findings": verify("requirements", assessment.findings),
        "nice_to_have": verify("nice_to_have", assessment.nice_to_have),
    }
