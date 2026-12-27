"""Compare approved job requirements with evidence selected locally from a CV."""

import hashlib
import json
import re
import uuid
from difflib import SequenceMatcher

from pydantic import BaseModel, Field

from app.ai.budget import note_validation
from app.ai.client import AiClients, AiUnusableAnswer, ask_ai, load_prompt
from app.ai.runtime import processing_model
from app.config import settings

PROMPT = load_prompt("candidate_match", version=2)
WORDS = re.compile(r"[\w]+(?:[./-][\w]+)*(?:\+\+|#)?")
STOP_WORDS = {
    "a",
    "an",
    "and",
    "as",
    "at",
    "by",
    "for",
    "from",
    "in",
    "of",
    "on",
    "or",
    "the",
    "to",
    "with",
    "experience",
    "years",
    "year",
    "strong",
    "knowledge",
    "ability",
    "proficiency",
    "skills",
    "using",
    "required",
}


def matching_input(description: dict, profile: dict) -> dict:
    """Only terms from the job and numeric experience can cross the provider boundary."""
    requirements = list(dict.fromkeys(description.get("requirements", [])))
    sources = [*profile["skills"], *profile["education"], *profile["languages"]]
    if profile["current_title"]:
        sources.append(profile["current_title"])
    for role in profile["work_history"]:
        # Summaries can mention a missing qualification or describe a colleague.
        # Use the extracted, source-checked skills list for technology evidence.
        if role["title"]:
            sources.append(role["title"])

    # A name, employer, school, or contact detail can occur even inside a skill
    # or summary. Send indices/terms taken from the recruiter's requirements,
    # never the original strings supplied by a candidate.
    source_words = [WORDS.findall(source.casefold()) for source in sources]
    evidence = []
    for requirement in requirements:
        words = WORDS.findall(requirement.casefold())
        phrases = set()
        for source in source_words:
            for start, _, size in SequenceMatcher(
                None, words, source, autojunk=False
            ).get_matching_blocks():
                phrase = words[start : start + size]
                if any(
                    word not in STOP_WORDS and not word.isdecimal() for word in phrase
                ):
                    phrases.add(" ".join(phrase))
        evidence.append(sorted(phrases))
    return {
        "requirements": requirements,
        "evidence": evidence,
        "total_years": profile["years_of_experience"],
    }


def match_key(description: dict, payload: dict) -> str:
    values = [
        description,
        payload,
        PROMPT.id,
        processing_model().id,
    ]
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


class Finding(BaseModel):
    requirement_index: int = Field(ge=0)
    supported: bool
    evidence: list[str]
    reason: str = Field(default="", max_length=600)


class Assessment(BaseModel):
    findings: list[Finding]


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

    def assess(inputs, step):
        answer = ask_ai(
            clients,
            model,
            feature="candidate_match",
            prompt=prompt,
            text=json.dumps(inputs),
            response_model=Assessment,
            max_output_tokens=2048,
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
        # Only the local CV pilot opts into an extra model call.
        if not (model.is_local and settings.cv_profile_agent_enabled):
            raise
        # Regenerate from the original de-identified evidence and a service-owned
        # correction. Never use a rejected model citation as evidence.
        return assess(payload | {"correction": str(error)}, "repair match")


def validated_report(assessment: Assessment, payload: dict) -> dict:
    requirements = payload["requirements"]
    findings = sorted(
        assessment.findings, key=lambda finding: finding.requirement_index
    )
    if [f.requirement_index for f in findings] != list(range(len(requirements))):
        raise AiUnusableAnswer(
            f"Return exactly one finding per requirement, using these indices: {list(range(len(requirements)))}."
        )
    points = []
    for index, finding in enumerate(findings):
        allowed = payload["evidence"][index]
        if (finding.supported and not finding.evidence) or not set(
            finding.evidence
        ).issubset(allowed):
            raise AiUnusableAnswer(
                f"For requirement_index {index}, cite only exact strings from evidence[{index}]. "
                "When evidence is insufficient, set supported to false. Use [] if nothing can be cited."
            )
        points.append(
            {
                "requirement": requirements[index],
                "supported": finding.supported,
                "evidence": finding.evidence,
                "reason": finding.reason
                or (
                    "The cited profile evidence supports this requirement."
                    if finding.supported
                    else "The profile does not establish all parts of this requirement."
                ),
            }
        )
    met = sum(point["supported"] for point in points)
    return {
        "score": round(100 * met / len(points)) if points else 0,
        "summary": f"The profile supports {met} of {len(points)} listed requirements.",
        "findings": points,
    }
