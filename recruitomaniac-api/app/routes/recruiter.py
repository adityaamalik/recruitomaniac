import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import select, update

from app.accounts import LoggedInUser
from app.ai.budget import account_for
from app.ai.client import AiClientsDep, available_models, choose_model
from app.ai.job_description import (
    EstimatedField,
    GenerateRequest,
    JobBrief,
    JobDescription,
    generate_job_description,
)
from app.ai.requirements import (
    NeedsClarification,
    RequirementsDraft,
    RequirementsRequest,
    run_requirements,
)
from app.cv_uploads import UploadedCandidate, save_uploads
from app.database import DbSession
from app.models import AiCall, Candidate, Job, Opening
from app.routes.candidate_review import HiringStatus, ReviewRow, review_row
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


# A job starts as a "draft". The recruiter marks it "ready" after checking it.
JobStatus = Literal["draft", "ready"]


class GeneratedJobDescription(BaseModel):
    """A job description the AI wrote, and the ID of that AI call.

    The web app sends the ID back when saving the job, so the job records which
    model and prompt version wrote it.
    """

    ai_call_id: uuid.UUID
    description: JobDescription


class JobCreate(JobBrief):
    """What the web app sends to save a job: the brief, plus the description.

    It inherits `brief` from JobBrief, with the same length rules.
    """

    description: JobDescription
    # From GeneratedJobDescription. Optional, so a job can be saved without it.
    ai_call_id: uuid.UUID | None = None


class JobSummary(BaseModel):
    """A job in the list: enough to show a row on the dashboard."""

    id: uuid.UUID
    title: str
    status: JobStatus
    created_by: str  # the email of the person who saved it
    created_at: datetime


class DashboardJob(JobSummary):
    has_opening: bool


class JobOut(JobSummary):
    """One job, with everything in it."""

    brief: str
    description: JobDescription
    # When it last changed. The web app sends it back when saving an edit, so we
    # can tell if someone else saved in between (see `update_job`).
    updated_at: datetime


class JobUpdate(BaseModel):
    """What the web app sends to save an edited job description."""

    description: JobDescription
    updated_at: datetime  # the `updated_at` the recruiter started editing from


class StatusUpdate(BaseModel):
    status: JobStatus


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
        updated_at=job.updated_at,
    )


def find_company_job(
    db: DbSession, job_id: uuid.UUID, company_id: uuid.UUID, lock: bool = False
) -> Job:
    """Return the job if it belongs to the company. Otherwise stop with a 404.

    Another company's job gets the same answer as a job that doesn't exist,
    so nobody can find out which IDs belong to other companies.

    lock=True locks the job's row until the request saves (commits). Another
    request that wants to change the same job waits until then.
    """
    query = select(Job).where(Job.id == job_id, Job.company_id == company_id)
    if lock:
        query = query.with_for_update()

    job = db.scalars(query).one_or_none()
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Job not found.")
    return job


def keep_estimates(old: JobDescription, new: JobDescription) -> list[EstimatedField]:
    """Which details are still AI estimates after an edit.

    A detail stays marked only if it was an estimate before, the recruiter
    didn't change it, and didn't remove the mark (by confirming it's right).
    """
    return [
        field
        for field in new.estimated_fields
        if field in old.estimated_fields and getattr(new, field) == getattr(old, field)
    ]


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


# POST /recruiter/job-descriptions/generate turns a short brief into a full job
# description. Nothing is saved: the result goes back to the web app.
#
# FastAPI reads the request body into `body` and checks it against
# GenerateRequest. A brief that's too short or too long gets a 422 error without
# calling the AI. So does a model that isn't available (see choose_model).
@router.post("/job-descriptions/generate")
def generate(
    body: GenerateRequest, user: LoggedInUser, ai: AiClientsDep
) -> GeneratedJobDescription:
    model = choose_model(available_models(ai), wanted_id=body.model)
    with account_for():
        answer = generate_job_description(
            ai, model, body.brief, company_id=user.company_id
        )
    return GeneratedJobDescription(ai_call_id=answer.call_id, description=answer.output)


@router.post("/requirements/draft")
def requirements_draft(
    body: RequirementsRequest, user: LoggedInUser, ai: AiClientsDep
) -> NeedsClarification | RequirementsDraft:
    """Review a brief, or finish a previous round with answers (an empty list skips)."""
    with account_for():
        return run_requirements(body, ai, user.company_id)


# POST /recruiter/jobs saves a job for the user's company.
# status_code=201 means "created".
@router.post("/jobs", status_code=status.HTTP_201_CREATED)
def create_job(body: JobCreate, user: LoggedInUser, db: DbSession) -> JobOut:
    if body.ai_call_id is not None:
        # Only link a successful job description call made for this company.
        ai_call = db.scalars(
            select(AiCall).where(
                AiCall.id == body.ai_call_id,
                AiCall.company_id == user.company_id,
                AiCall.feature == "job_description",
                AiCall.succeeded,
            )
        ).one_or_none()
        if ai_call is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Unknown AI call."
            )

    job = Job(
        company_id=user.company_id,
        created_by=user,
        brief=body.brief,
        # mode="json" turns values like WorkMode.REMOTE into plain text ("remote").
        description=body.description.model_dump(mode="json"),
        ai_call_id=body.ai_call_id,
    )
    db.add(job)
    if body.ai_call_id is not None:
        db.flush()
        same_generation = (
            AiCall.operation_id == ai_call.operation_id
            if ai_call.operation_id
            else AiCall.id == ai_call.id
        )
        db.execute(
            update(AiCall)
            .where(
                AiCall.company_id == user.company_id,
                same_generation,
                AiCall.job_id.is_(None),
            )
            .values(job_id=job.id)
        )
    db.commit()
    return job_out(job)


# GET /recruiter/jobs lists the company's jobs, newest first.
@router.get("/jobs")
def list_jobs(user: LoggedInUser, db: DbSession) -> list[DashboardJob]:
    # Readiness is an editorial state. A job is published while any opening is live.
    has_opening = (
        select(Opening.id).where(Opening.job_id == Job.id, Opening.is_open).exists()
    )
    rows = db.execute(
        select(Job, has_opening)
        .where(Job.company_id == user.company_id)
        .order_by(Job.created_at.desc())
    )
    return [
        DashboardJob(
            id=job.id,
            title=job.description["title"],
            status=job.status,
            created_by=job.created_by.email,
            created_at=job.created_at,
            has_opening=published,
        )
        for job, published in rows
    ]


# GET /recruiter/jobs/{job_id} returns one job.
# FastAPI reads `job_id` from the address, and returns 422 if it isn't an ID.
@router.get("/jobs/{job_id}")
def get_job(job_id: uuid.UUID, user: LoggedInUser, db: DbSession) -> JobOut:
    return job_out(find_company_job(db, job_id, user.company_id))


@router.get("/jobs/{job_id}/candidates")
def list_candidates(
    job_id: uuid.UUID,
    user: LoggedInUser,
    db: DbSession,
    view: Literal["uploads", "review"] = "uploads",
    status: HiringStatus | None = None,
) -> list[ReviewRow] | list[UploadedCandidate]:
    job = find_company_job(db, job_id, user.company_id)
    if view == "review":
        query = select(Candidate).where(
            Candidate.job_id == job.id, Candidate.company_id == user.company_id
        )
        if status:
            query = query.where(Candidate.status == status)
        rows = db.scalars(
            query.order_by(Candidate.created_at.desc(), Candidate.id.desc())
        )
        decisions = [review_row(db, row) for row in rows]
        return sorted(
            decisions,
            key=lambda row: row.score if row.score is not None else -1,
            reverse=True,
        )
    rows = db.scalars(
        select(Candidate)
        .where(
            Candidate.job_id == job.id,
            # Public applications are listed on the opening they were submitted to.
            Candidate.uploaded_by_id.is_not(None),
        )
        .order_by(Candidate.created_at.desc(), Candidate.id.desc())
    )
    return [UploadedCandidate.model_validate(row, from_attributes=True) for row in rows]


@router.post("/jobs/{job_id}/candidates", status_code=status.HTTP_201_CREATED)
def upload_candidates(
    job_id: uuid.UUID, files: list[UploadFile], user: LoggedInUser, db: DbSession
) -> list[UploadedCandidate]:
    job = find_company_job(db, job_id, user.company_id)
    return save_uploads(files, job.id, user, db)


# PATCH /recruiter/jobs/{job_id} saves the recruiter's edits to the description.
@router.patch("/jobs/{job_id}")
def update_job(
    job_id: uuid.UUID, body: JobUpdate, user: LoggedInUser, db: DbSession
) -> JobOut:
    job = find_company_job(db, job_id, user.company_id, lock=True)

    # Colleagues share jobs, so two people could edit the same one. If it changed
    # after this recruiter opened it, saving would silently undo the other edit.
    if job.updated_at != body.updated_at:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="Someone else changed this job while you were editing it.",
        )

    old = JobDescription.model_validate(job.description)
    new = body.description
    new.estimated_fields = keep_estimates(old, new)

    if new != old:
        job.description_edited_at = datetime.now(UTC)
    job.description = new.model_dump(mode="json")
    db.commit()  # `updated_at` changes by itself (see `onupdate` in app/models.py)
    return job_out(job)


# PATCH /recruiter/jobs/{job_id}/status marks a job "ready", or back to "draft".
@router.patch("/jobs/{job_id}/status")
def update_job_status(
    job_id: uuid.UUID, body: StatusUpdate, user: LoggedInUser, db: DbSession
) -> JobOut:
    job = find_company_job(db, job_id, user.company_id)
    job.status = body.status
    db.commit()
    return job_out(job)
