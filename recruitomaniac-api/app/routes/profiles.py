"""Company-private profile reads and retries for either intake path."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Body, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.accounts import LoggedInUser
from app.ai.candidate_profile import CandidateProfile
from app.ai.cv_agent import CitedProfile
from app.database import DbSession
from app.match_feedback import (
    RequirementReview,
    ScoreReview,
    reviewer_feedback,
    save_feedback,
)
from app.match_worker import match_inputs
from app.models import Candidate, CvLinkCheck
from app.processing import processing_status
from app.research_activity import requeue

router = APIRouter(prefix="/recruiter/candidates", tags=["candidate profiles"])


class ProfileRead(BaseModel):
    budget_paused_at_step: str | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    profile_status: Literal["pending", "done", "failed"]
    profile_error: str | None
    profile: CitedProfile | CandidateProfile | None


def company_candidate(
    candidate_id: uuid.UUID, user: LoggedInUser, db: DbSession, *, lock: bool = False
) -> Candidate:
    query = select(Candidate).where(
        Candidate.id == candidate_id, Candidate.company_id == user.company_id
    )
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise HTTPException(404, "Candidate not found.")
    return row


@router.get("/{candidate_id}/profile")
def read_profile(
    candidate_id: uuid.UUID, user: LoggedInUser, db: DbSession, response: Response
) -> ProfileRead:
    row = company_candidate(candidate_id, user, db)
    response.headers["Cache-Control"] = "private, no-store"
    return ProfileRead.model_validate(row, from_attributes=True)


@router.post("/{candidate_id}/profile/retry")
def retry_profile(
    candidate_id: uuid.UUID, user: LoggedInUser, db: DbSession, response: Response
) -> ProfileRead:
    row = company_candidate(candidate_id, user, db, lock=True)
    # Replayed clicks leave a pending or already completed read alone.
    if row.profile_status == "failed":
        row.profile_status = "pending"
        row.profile_error = None
    result = ProfileRead.model_validate(row, from_attributes=True)
    db.commit()
    response.headers["Cache-Control"] = "private, no-store"
    return result


def match_report(db: DbSession, row: Candidate) -> dict:
    stale = False
    if row.match_result is not None:
        _, current_key = match_inputs(db, row)
        stale = row.match_key != current_key
    return {
        "status": row.match_status,
        "stale": stale,
        "result": row.match_result,
        "budget_paused": row.budget_paused_at_step == "match",
        "profile_status": row.profile_status,
        "profile_error": row.profile_error,
    }


@router.get("/{candidate_id}/match")
def read_match(
    candidate_id: uuid.UUID, user: LoggedInUser, db: DbSession, response: Response
):
    response.headers["Cache-Control"] = "private, no-store"
    row = company_candidate(candidate_id, user, db)
    report = match_report(db, row)
    if row.match_call_id and not report["stale"]:
        report["call_id"] = row.match_call_id
        report["feedback"] = reviewer_feedback(db, row.match_call_id, user.id)
    return report


@router.put("/{candidate_id}/match/{call_id}/feedback", status_code=204)
def review_match(
    candidate_id: uuid.UUID,
    call_id: uuid.UUID,
    user: LoggedInUser,
    db: DbSession,
    review: Annotated[ScoreReview | RequirementReview, Body(discriminator="section")],
):
    row = company_candidate(candidate_id, user, db, lock=True)
    save_feedback(db, row, call_id, user.id, review)
    db.commit()


@router.post("/{candidate_id}/match/retry")
def retry_match(
    candidate_id: uuid.UUID, user: LoggedInUser, db: DbSession, response: Response
):
    response.headers["Cache-Control"] = "private, no-store"
    row = company_candidate(candidate_id, user, db, lock=True)
    report = match_report(db, row)
    if row.match_status == "failed" or report["stale"]:
        row.match_status = "pending"
    report["status"] = row.match_status
    db.commit()
    return report


@router.get("/{candidate_id}/processing")
def read_processing(
    candidate_id: uuid.UUID, user: LoggedInUser, db: DbSession, response: Response
):
    response.headers["Cache-Control"] = "private, no-store"
    return processing_status(db, company_candidate(candidate_id, user, db))


@router.get("/{candidate_id}/link-validation")
def link_validation(
    candidate_id: uuid.UUID, user: LoggedInUser, db: DbSession, response: Response
):
    response.headers["Cache-Control"] = "private, no-store"
    candidate = company_candidate(candidate_id, user, db)
    run = db.get(CvLinkCheck, candidate_id)
    if run is None:
        if candidate.match_result is not None:
            status = "not_run"
        elif candidate.profile_status == "failed" or candidate.match_status == "failed":
            status = "blocked"
        else:
            status = "waiting_for_match"
        return {"status": status, "links": [], "checked_at": None}
    return {
        "status": run.status,
        "links": run.links or [],
        "research": run.research,
        "checked_at": run.checked_at,
    }


@router.post("/{candidate_id}/link-validation/retry", status_code=204)
def queue_link_validation(candidate_id: uuid.UUID, user: LoggedInUser, db: DbSession):
    candidate = company_candidate(candidate_id, user, db, lock=True)
    if candidate.match_result is None:
        raise HTTPException(409, "Complete the job match before checking links.")
    run = db.get(CvLinkCheck, candidate_id, with_for_update=True)
    if run is None:
        db.add(CvLinkCheck(candidate_id=candidate_id))
    elif run.status != "pending":
        run.status, run.links, run.checked_at = "pending", None, None
        run.attempts, run.claim_until = 0, None
    db.commit()


@router.post("/{candidate_id}/claim-validation/retry", status_code=204)
def queue_research(candidate_id: uuid.UUID, user: LoggedInUser, db: DbSession):
    candidate = company_candidate(candidate_id, user, db, lock=True)
    if candidate.match_result is None:
        raise HTTPException(409, "Complete the job match before investigating claims.")
    run = db.get(CvLinkCheck, candidate_id, with_for_update=True)
    if run is None:
        db.add(CvLinkCheck(candidate_id=candidate_id, research={"status": "pending"}))
    elif not run.research or run.research["status"] not in ("pending", "running"):
        run.research = requeue(run.research)
        run.research_until = None
    db.commit()
