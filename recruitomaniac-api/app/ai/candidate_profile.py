"""Build and check a factual profile from the text of one CV."""

import json
import re
import uuid
from datetime import date
from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.ai.budget import note_validation
from app.ai.client import (
    AiAnswer,
    AiClients,
    AiModel,
    AiUnavailable,
    AiUnusableAnswer,
    ask_ai,
    load_prompt,
)
from app.ai.providers.ollama import model_inventory

PROMPT = load_prompt("candidate_profile", version=5)
MODEL = AiModel("ollama", "qwen3.5:latest")
MAX_OUTPUT_TOKENS = 4096

# Keep the precision supplied by the CV. A year alone never becomes January 1.
CvDate = Annotated[str, Field(pattern=r"^[0-9]{4}(-(0[1-9]|1[0-2]))?$")]


class ProfileFields(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Employment(ProfileFields):
    company: str | None
    title: str | None
    start: CvDate | None
    end: CvDate | None
    summary: str | None
    date_warning: str | None = Field(
        default=None, exclude_if=lambda value: value is None
    )


class CandidateProfile(ProfileFields):
    name: str | None
    contact_email: EmailStr | None
    location: str | None
    current_title: str | None
    years_of_experience: float | None = Field(ge=0, allow_inf_nan=False)
    skills: list[str]
    work_history: list[Employment]
    education: list[str]
    languages: list[str]
    # Profiles saved before these sections were introduced remain readable.
    projects: list[str] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    accomplishments: list[str] = Field(default_factory=list)


class ProfileProposal(CandidateProfile):
    # Used during verification only. The stored profile omits the source quote.
    experience_evidence: str | None = None


def experience_is_supported(proposal: ProfileProposal, pages: list[str]) -> bool:
    if proposal.years_of_experience is None:
        return True
    quote = " ".join((proposal.experience_evidence or "").casefold().split())
    if not quote or not any(
        quote in " ".join(page.casefold().split()) for page in pages
    ):
        return False
    # Date ranges alone are insufficient evidence. Require some descriptive text.
    if not any(char.isalpha() for char in quote):
        return False
    numbers = re.findall(r"(?<!\w)\d+(?:[.,]\d+)?(?!\w)", quote)
    if numbers:
        return any(
            float(n.replace(",", ".")) == proposal.years_of_experience for n in numbers
        )
    words = [
        "zero",
        "one",
        "two",
        "three",
        "four",
        "five",
        "six",
        "seven",
        "eight",
        "nine",
        "ten",
        "eleven",
        "twelve",
    ]
    return any(
        proposal.years_of_experience == value and word in quote.split()
        for value, word in enumerate(words)
    )


def reversed_dates(job: Employment) -> bool:
    if job.start is None or job.end is None:
        return False
    precision = min(len(job.start), len(job.end))
    return job.end[:precision] < job.start[:precision]


def literal_matches(term: str, pages: list[str]):
    """Yield the original page and matched span; a PDF line break can split a skill."""
    words = term.casefold().split()
    if not words:
        return
    phrase = r"\s+".join(re.escape(word) for word in words)
    pattern = re.compile(r"(?<!\w)" + phrase + r"(?!\w)")
    for number, page in enumerate(pages, start=1):
        folded = page.casefold()
        if match := pattern.search(folded):
            start, end = match.span()
            # Case folding can expand a character (e.g. ß to ss). Keep offsets in
            # the original PDF text so the search tool can return a verbatim excerpt.
            if len(folded) != len(page):
                offsets = [i for i, char in enumerate(page) for _ in char.casefold()]
                start, end = offsets[start], offsets[end - 1] + 1
            yield number, page, start, end


def skill_pages(skill: str, pages: list[str]) -> list[int]:
    return [number for number, _, _, _ in literal_matches(skill, pages)]


def profile_errors(profile: CandidateProfile, pages: list[str]) -> list[str]:
    errors = []
    for index, skill in enumerate(profile.skills):
        if not skill_pages(skill, pages):
            errors.append(
                f"skills[{index}] has no literal evidence in the CV. Remove it."
            )

    for index, job in enumerate(profile.work_history):
        if reversed_dates(job):
            errors.append(
                f"work_history[{index}] ends before it starts. Check this role's dates in the CV. "
                "If their order cannot be established, return null for both dates."
            )

    # Use a generous upper bound: overlapping jobs can't create extra calendar years.
    jobs = profile.work_history
    if (
        profile.years_of_experience is not None
        and jobs
        and all(job.start for job in jobs)
    ):
        covered_years = set()
        for job in jobs:
            first = int(job.start[:4])
            last = int(job.end[:4]) if job.end else date.today().year
            covered_years.update(range(first, last + 1))
        if profile.years_of_experience > len(covered_years):
            errors.append(
                "Years of experience exceed the documented work history. Use null if uncertain."
            )
    return errors


def resolve_profile_model(clients: AiClients, model: AiModel) -> AiModel:
    # Resolve a mutable tag once. Inspection and extraction share this pinned digest.
    if model.is_local and not model.digest:
        inventory = model_inventory(clients.ollama)
        digest = next(
            (item.get("digest") for item in inventory if item["name"] == model.name),
            None,
        )
        if not digest:
            raise AiUnavailable(
                f"The worker cannot find {model.name}. Start Ollama and install the model, then retry."
            )
        model = AiModel("ollama", model.name, digest)
    return model


def build_profile(
    clients: AiClients,
    pages: list[str],
    company_id: uuid.UUID,
    *,
    max_output_tokens: int = MAX_OUTPUT_TOKENS,
    model: AiModel = MODEL,
    prompt=PROMPT,
    focus: list[str] | None = None,
) -> AiAnswer[CandidateProfile]:
    model = resolve_profile_model(clients, model)
    payload = {"cv_pages": pages}
    if focus:
        payload["selected_passages"] = focus
    for correction in range(3):  # Initial read and at most two corrections.
        try:
            answer = ask_ai(
                clients,
                model,
                feature="candidate_profile",
                step=f"repair {correction}" if correction else "read profile",
                prompt=prompt,
                text=json.dumps(payload, ensure_ascii=False),
                response_model=ProfileProposal,
                max_output_tokens=max_output_tokens,
                company_id=company_id,
            )
        except AiUnusableAnswer:
            errors = [
                "Return all required schema fields with their specified types and no additional fields."
            ]
        else:
            # Warnings describe checks made by this service, not model assertions.
            for job in answer.output.work_history:
                job.date_warning = None
            errors = profile_errors(answer.output, pages)
            if not experience_is_supported(answer.output, pages):
                errors.append(
                    "Experience needs an explicit total quoted from the CV. Otherwise set it to null."
                )
            # After the bounded repairs, a bad date pair should not discard an
            # otherwise validated profile. Never guess which date is wrong.
            # Only recover when chronology is the sole remaining validation error.
            invalid_jobs = [
                job for job in answer.output.work_history if reversed_dates(job)
            ]
            if correction == 2 and invalid_jobs and len(errors) == len(invalid_jobs):
                for job in invalid_jobs:
                    job.start = job.end = None
                    job.date_warning = (
                        "The CV reader could not establish the order of this role's dates. "
                        "Dates have been omitted. Check the original CV."
                    )
                errors = profile_errors(answer.output, pages)
            note_validation(answer.call_id, not errors)
            if not errors:
                profile = CandidateProfile.model_validate(
                    answer.output.model_dump(exclude={"experience_evidence"})
                )
                return AiAnswer(profile, answer.call_id)
            payload["previous_answer"] = answer.output.model_dump(mode="json")
        payload["validation_errors"] = errors
    raise AiUnusableAnswer("The profile still failed validation. " + " ".join(errors))
