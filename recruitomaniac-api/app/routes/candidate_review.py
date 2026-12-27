"""A company's recruiter decisions and the evidence available for each decision."""

import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel

from app.accounts import LoggedInUser
from app.database import DbSession
from app.models import Candidate
from app.retention import deletion_date, erase
from app.routes.profiles import company_candidate, match_report

router = APIRouter(prefix="/recruiter/candidates", tags=["candidate review"])
HiringStatus = Literal["new", "shortlisted", "rejected"]


class Decision(BaseModel):
    status: HiringStatus


class ReviewRow(BaseModel):
    id: uuid.UUID
    job_id: uuid.UUID
    name: str
    status: HiringStatus
    profile_status: str
    match_status: str
    supported_count: int | None
    requirement_count: int | None
    score: int | None
    delete_after: datetime | None
    rejected_at: datetime | None


def review_row(db: DbSession, candidate: Candidate) -> ReviewRow:
    report = match_report(db, candidate)
    name = (candidate.application or {}).get("name") or (candidate.profile or {}).get(
        "name"
    )
    # Old scores are still available in the detail view. Only current scores
    # appear in the ranked list, so editing a JD cannot silently misorder it.
    score = (
        report["result"]["score"]
        if report["status"] == "done" and not report["stale"]
        else None
    )
    # Older reports can have a score without per-requirement findings.
    findings = report["result"].get("findings") if score is not None else None
    return ReviewRow(
        supported_count=sum(item["supported"] for item in findings)
        if findings is not None
        else None,
        requirement_count=len(findings) if findings is not None else None,
        id=candidate.id,
        job_id=candidate.job_id,
        name=name or candidate.original_filename,
        status=candidate.status,
        profile_status=candidate.profile_status,
        match_status="stale" if report["stale"] else report["status"],
        score=score,
        delete_after=deletion_date(candidate.rejected_at),
        rejected_at=candidate.rejected_at.astimezone(UTC)
        if candidate.rejected_at
        else None,
    )


@router.get("/{candidate_id}")
def detail(
    candidate_id: uuid.UUID, user: LoggedInUser, db: DbSession, response: Response
) -> ReviewRow:
    response.headers["Cache-Control"] = "private, no-store"
    return review_row(db, company_candidate(candidate_id, user, db))


@router.patch("/{candidate_id}/status")
def decide(
    candidate_id: uuid.UUID,
    body: Decision,
    user: LoggedInUser,
    db: DbSession,
    response: Response,
) -> ReviewRow:
    row = company_candidate(candidate_id, user, db, lock=True)
    if row.status != body.status:
        row.status = body.status
        row.rejected_at = datetime.now(UTC) if body.status == "rejected" else None
    result = review_row(db, row)
    db.commit()
    response.headers["Cache-Control"] = "private, no-store"
    return result


@router.delete("/{candidate_id}", status_code=204)
def delete_candidate(candidate_id: uuid.UUID, user: LoggedInUser, db: DbSession):
    erase(db, company_candidate(candidate_id, user, db, lock=True))
    db.commit()
