"""Start a search on demand and show its latest complete results to the opening's company."""

import logging
import uuid
from datetime import UTC, datetime, timedelta

import httpx
from fastapi import APIRouter, BackgroundTasks, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.accounts import LoggedInUser
from app.ai.budget import account_for
from app.ai.client import AiBudgetExceeded, AiClients, AiClientsDep, AiError
from app.ai.sourcing import find_prospects
from app.config import settings
from app.database import DbSession, engine
from app.models import Job, Opening, SourcingReport
from app.routes.openings import company_opening
from app.sourcing_web import BrowsingTools, SearchUnavailable

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/recruiter", tags=["prospect sourcing"])
RUN_LEASE = timedelta(minutes=30)


def enabled():
    return settings.ai_environment == "local" or settings.hosted_sourcing_enabled


def report_status(report):
    if report is None:
        return "not_started", None
    if report.run_id is not None:
        if report.expires_at > datetime.now(UTC):
            return "running", None
        return "failed", "The search was interrupted. Start a new search to retry."
    return ("failed", report.error) if report.error else ("done", None)


@router.get("/sourcing")
def dashboard(
    user: LoggedInUser,
    db: DbSession,
    response: Response,
    job_id: uuid.UUID | None = None,
):
    response.headers["Cache-Control"] = "private, no-store"
    if not enabled():
        return {"enabled": False, "openings": []}
    query = (
        select(Opening, SourcingReport)
        .join(Job, Opening.job_id == Job.id)
        .outerjoin(SourcingReport, SourcingReport.opening_id == Opening.id)
        .where(Job.company_id == user.company_id)
        .order_by(Opening.is_open.desc(), Opening.created_at.desc(), Opening.id)
    )
    if job_id is not None:
        query = query.where(Opening.job_id == job_id)
    openings = []
    for opening, report in db.execute(query):
        status, error = report_status(report)
        openings.append(
            {
                "id": opening.id,
                "title": opening.description["title"],
                "location": opening.description["location"],
                "published_at": opening.created_at,
                "is_open": opening.is_open,
                "status": status,
                "error": error,
                "completed_at": report.completed_at if report else None,
                "prospects": report.prospects if report else [],
            }
        )
    return {"enabled": True, "openings": openings}


def run_search(
    opening_id: uuid.UUID,
    run_id: uuid.UUID,
    company_id: uuid.UUID,
    job_id: uuid.UUID,
    description: dict,
    clients: AiClients,
):
    results, error = [], None
    try:
        # External work happens after the queue transaction releases its DB connection.
        with account_for(job_id=job_id), httpx.Client(timeout=25) as client:
            results = find_prospects(
                description, company_id, clients, BrowsingTools(client)
            )
    except SearchUnavailable as exc:
        error = str(exc)
    except AiBudgetExceeded:
        error = "The company AI budget cannot cover this search."
    except AiError:
        error = "The sourcing model could not finish. Check AI usage and try again."
    except Exception as exc:  # noqa: BLE001 -- never log raw source text or contacts
        logger.warning("Sourcing search failed: %s", type(exc).__name__)
        error = "The search could not finish. Try again."
    with Session(engine) as db, db.begin():
        opening = db.get(Opening, opening_id, with_for_update=True)
        report = db.get(SourcingReport, opening_id)
        if not report or report.run_id != run_id:
            return
        if not opening.is_open:
            error = "The opening closed during the search."
        report.run_id, report.expires_at, report.error = None, None, error
        if error is None:
            report.prospects, report.completed_at = results, datetime.now(UTC)


@router.post("/openings/{opening_id}/sourcing", status_code=202)
def start_search(
    opening_id: uuid.UUID,
    user: LoggedInUser,
    db: DbSession,
    tasks: BackgroundTasks,
    clients: AiClientsDep,
):
    opening = company_opening(db, opening_id, user.company_id, lock=True)
    if not enabled():
        raise HTTPException(403, "Live sourcing is disabled for this deployment.")
    if not opening.is_open:
        raise HTTPException(409, "Sourcing requires an open published job.")
    report = db.get(SourcingReport, opening_id)
    if report_status(report)[0] == "running":
        return {"status": "running"}
    if report is None:
        report = SourcingReport(opening_id=opening_id)
        db.add(report)
    run_id = uuid.uuid4()
    report.run_id, report.error = run_id, None
    report.expires_at = datetime.now(UTC) + RUN_LEASE
    tasks.add_task(
        run_search,
        opening_id,
        run_id,
        user.company_id,
        opening.job_id,
        opening.description,
        clients,
    )
    db.commit()
    return {"status": "running"}
