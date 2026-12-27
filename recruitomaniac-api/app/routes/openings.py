"""Publish a reviewed description and browse open jobs across companies."""

import uuid
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from app.accounts import LoggedInUser
from app.ai.job_description import JobDescription
from app.database import DbSession
from app.models import Company, Job, Opening
from app.routes.recruiter import find_company_job

router = APIRouter(tags=["openings"])
Question = Literal[
    "expected_salary", "willing_to_relocate", "notice_period", "portfolio"
]


class PublishOpening(BaseModel):
    questions: list[Question]


class OpeningSummary(BaseModel):
    id: uuid.UUID
    title: str
    company: str
    location: str
    is_open: bool


class OpeningDetails(OpeningSummary):
    description: JobDescription
    questions: list[Question]


def summary(opening: Opening, company: str) -> OpeningSummary:
    return OpeningSummary(
        id=opening.id,
        title=opening.description["title"],
        location=opening.description["location"],
        company=company,
        is_open=opening.is_open,
    )


@router.post("/recruiter/jobs/{job_id}/openings", status_code=201)
def publish(
    job_id: uuid.UUID, body: PublishOpening, user: LoggedInUser, db: DbSession
) -> OpeningSummary:
    job = find_company_job(db, job_id, user.company_id, lock=True)
    if job.status != "ready":
        raise HTTPException(409, "Mark the description ready before publishing.")
    # Copy the reviewed content. A later JD edit must not change an advertised role.
    opening = Opening(
        job_id=job.id,
        description=job.description,
        questions=list(dict.fromkeys(body.questions)),
    )
    db.add(opening)
    db.commit()
    return summary(opening, user.company.name)


@router.get("/recruiter/jobs/{job_id}/openings")
def for_description(
    job_id: uuid.UUID, user: LoggedInUser, db: DbSession
) -> list[OpeningSummary]:
    job = find_company_job(db, job_id, user.company_id)
    rows = db.scalars(
        select(Opening)
        .where(Opening.job_id == job.id)
        .order_by(Opening.created_at.desc())
    )
    return [summary(row, user.company.name) for row in rows]


def company_opening(
    db: DbSession, opening_id: uuid.UUID, company_id: uuid.UUID, *, lock: bool = False
) -> Opening:
    query = (
        select(Opening)
        .join(Job)
        .where(Opening.id == opening_id, Job.company_id == company_id)
    )
    row = db.scalar(query.with_for_update(of=Opening) if lock else query)
    if row is None:
        raise HTTPException(404, "Opening not found.")
    return row


@router.post("/recruiter/openings/{opening_id}/close", status_code=204)
def close(opening_id: uuid.UUID, user: LoggedInUser, db: DbSession) -> None:
    opening = company_opening(db, opening_id, user.company_id)
    opening.is_open = False
    db.commit()


public_openings = (
    select(Opening, Company.name)
    .join(Job, Opening.job_id == Job.id)
    .join(Company, Job.company_id == Company.id)
    .where(Opening.is_open)
)


@router.get("/openings")
def browse(db: DbSession) -> list[OpeningSummary]:
    return [
        summary(row, company)
        for row, company in db.execute(
            public_openings.order_by(Opening.created_at.desc())
        )
    ]


@router.get("/openings/{opening_id}")
def details(opening_id: uuid.UUID, db: DbSession) -> OpeningDetails:
    result = db.execute(public_openings.where(Opening.id == opening_id)).one_or_none()
    if result is None:
        raise HTTPException(404, "Opening not found.")
    row, company = result
    return OpeningDetails(
        **summary(row, company).model_dump(),
        description=row.description,
        questions=row.questions,
    )
