import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from google import genai
from pydantic import BaseModel
from sqlalchemy import select

from app.accounts import LoggedInUser
from app.ai.job_description import (
    JobBrief,
    JobDescription,
    generate_job_description,
    get_gemini_client,
)
from app.database import DbSession
from app.models import Job
from app.security import get_current_user

# Routes used by recruiters, such as managing jobs and candidates.
# Every path here starts with "/recruiter".
#
# `dependencies=[...]` runs the login check before EVERY route in this file,
# so none of them can be used without logging in.
router = APIRouter(
    prefix="/recruiter",
    tags=["recruiter"],
    dependencies=[Depends(get_current_user)],
)


# ---------------------------------------------------------------------------
# What the routes receive and send back
# ---------------------------------------------------------------------------


class JobCreate(JobBrief):
    """What the web app sends to save a job: the brief, plus the description.

    It inherits `brief` from JobBrief, with the same length rules.
    """

    description: JobDescription


class JobSummary(BaseModel):
    """A job in the list: enough to show a row on the dashboard."""

    id: uuid.UUID
    title: str
    status: str
    created_by: str  # the email of the person who saved it
    created_at: datetime


class JobOut(JobSummary):
    """One job, with everything in it."""

    brief: str
    description: JobDescription


def job_out(job: Job) -> JobOut:
    """Turn a row from the jobs table into what the API sends back."""
    return JobOut(
        id=job.id,
        title=job.description["title"],
        status=job.status,
        created_by=job.created_by.email,
        created_at=job.created_at,
        brief=job.brief,
        description=JobDescription.model_validate(job.description),
    )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


# POST /recruiter/job-descriptions/generate turns a short brief into a full job
# description. Nothing is saved: the result goes back to the web app.
#
# FastAPI reads the request body into `body` and checks it against JobBrief.
# A brief that's too short or too long gets a 422 error without calling Gemini.
@router.post("/job-descriptions/generate")
def generate(
    body: JobBrief,
    gemini: Annotated[genai.Client, Depends(get_gemini_client)],
) -> JobDescription:
    return generate_job_description(gemini, body.brief)


# POST /recruiter/jobs saves a job for the user's company.
# status_code=201 means "created".
@router.post("/jobs", status_code=status.HTTP_201_CREATED)
def create_job(body: JobCreate, user: LoggedInUser, db: DbSession) -> JobOut:
    job = Job(
        company_id=user.company_id,
        created_by=user,
        brief=body.brief,
        # mode="json" turns values like WorkMode.REMOTE into plain text ("remote").
        description=body.description.model_dump(mode="json"),
    )
    db.add(job)
    db.commit()
    return job_out(job)


# GET /recruiter/jobs lists the company's jobs, newest first.
@router.get("/jobs")
def list_jobs(user: LoggedInUser, db: DbSession) -> list[JobSummary]:
    jobs = db.scalars(
        select(Job)
        .where(Job.company_id == user.company_id)  # only this company's jobs
        .order_by(Job.created_at.desc())
    ).all()
    return [job_out(job) for job in jobs]


# GET /recruiter/jobs/{job_id} returns one job.
# FastAPI reads `job_id` from the address, and returns 422 if it isn't an ID.
@router.get("/jobs/{job_id}")
def get_job(job_id: uuid.UUID, user: LoggedInUser, db: DbSession) -> JobOut:
    job = db.scalars(
        select(Job).where(Job.id == job_id, Job.company_id == user.company_id)
    ).one_or_none()

    # Another company's job gets the same answer as a job that doesn't exist,
    # so nobody can find out which IDs belong to other companies.
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Job not found.")

    return job_out(job)
