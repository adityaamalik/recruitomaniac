from typing import Annotated

from fastapi import APIRouter, Depends
from google import genai

from app.ai.job_description import (
    JobBrief,
    JobDescription,
    generate_job_description,
    get_gemini_client,
)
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


# GET /recruiter/jobs lists the company's jobs.
@router.get("/jobs")
def list_jobs() -> list[dict]:
    # Saving jobs comes in issue #16, so there are no jobs to return yet.
    return []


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
