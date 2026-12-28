"""Private recruiter labels for a specific completed match."""

import uuid
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.match_worker import match_inputs
from app.models import Candidate, MatchFeedback, ReviewedMatch


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    comment: str | None = Field(default=None, max_length=1000, pattern=r"^[^\x00]*$")


class ScoreReview(Review):
    section: Literal["overall"]
    position: Literal[0] = 0
    assessment: Literal["accurate", "too_high", "too_low"]
    expected_score: int | None = Field(default=None, strict=True, ge=0, le=100)


class RequirementReview(Review):
    section: Literal["findings", "nice_to_have"]
    position: int = Field(strict=True, ge=0)
    # Agreement is a label too. Store the recruiter's assessment in the same
    # vocabulary as the model so evaluation can compare the two directly.
    assessment: Literal["matched", "partial", "insufficient_evidence"]


def reviewer_feedback(db: Session, call_id: uuid.UUID, reviewer_id: uuid.UUID):
    rows = db.scalars(
        select(MatchFeedback).filter_by(call_id=call_id, reviewer_id=reviewer_id)
    )
    return [
        (ScoreReview if row.section == "overall" else RequirementReview).model_validate(
            row, from_attributes=True
        )
        for row in rows
    ]


def save_feedback(
    db: Session,
    candidate: Candidate,
    call_id: uuid.UUID,
    reviewer_id: uuid.UUID,
    review: ScoreReview | RequirementReview,
):
    result = candidate.match_result
    if (
        candidate.match_status != "done"
        or candidate.match_call_id != call_id
        or not result
    ):
        raise HTTPException(409, "Refresh the match before reviewing it.")
    inputs, key = match_inputs(db, candidate)
    if candidate.match_key != key:
        raise HTTPException(
            409, "The match is outdated. Check again before reviewing it."
        )

    if isinstance(review, RequirementReview):
        if review.position >= len(result.get(review.section, [])):
            raise HTTPException(422, "Unknown requirement.")
    else:
        score = result["score"]
        # A quick rating still needs at least one possible score on the scale.
        allowed = {
            "too_high": range(score),
            "accurate": range(score, score + 1),
            "too_low": range(score + 1, 101),
        }[review.assessment]
        if not allowed:
            raise HTTPException(422, "This rating is outside the score range.")
        if review.expected_score is not None and review.expected_score not in allowed:
            raise HTTPException(422, "The expected score must agree with the rating.")

    # The caller locks the candidate across validation and write. A rerun
    # cannot replace the report or race the first snapshot during this edit.
    if db.scalar(select(ReviewedMatch.call_id).filter_by(call_id=call_id)) is None:
        db.add(
            ReviewedMatch(
                call_id=call_id, candidate_id=candidate.id, inputs=inputs, result=result
            )
        )
        db.flush()
    label = db.get(
        MatchFeedback, (call_id, reviewer_id, review.section, review.position)
    )
    if label is None:
        label = MatchFeedback(
            call_id=call_id,
            reviewer_id=reviewer_id,
            section=review.section,
            position=review.position,
        )
        db.add(label)
    label.assessment = review.assessment
    label.comment = review.comment or None
    if isinstance(review, ScoreReview):
        label.expected_score = review.expected_score
