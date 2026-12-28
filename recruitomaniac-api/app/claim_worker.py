"""Independent queue for evidence research. Never update match scores or decisions."""

import logging
from datetime import timedelta

import httpx
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import cv_storage
from app.ai.budget import account_for
from app.ai.client import AiBudgetExceeded, AiUnusableAnswer
from app.ai.validation import investigate
from app.cv_text import extract_cv_text
from app.database import engine
from app.match_worker import match_inputs
from app.models import Candidate, CvLinkCheck
from app.research_activity import Activity, search_count
from app.sourcing_web import BrowsingTools
from app.validation_web import ResearchTools

logger = logging.getLogger(__name__)
LEASE = timedelta(minutes=30)


class Cancelled(Exception):
    """The candidate was erased or the claim was superseded."""


def process_one(clients):
    with Session(engine) as db, db.begin():
        status = CvLinkCheck.research["status"].astext
        row = db.execute(
            select(CvLinkCheck, Candidate)
            .join(Candidate, Candidate.id == CvLinkCheck.candidate_id)
            .where(
                or_(
                    and_(status == "pending", CvLinkCheck.status != "pending"),
                    and_(status == "running", CvLinkCheck.research_until <= func.now()),
                )
            )
            .order_by(Candidate.created_at)
            .limit(1)
            .with_for_update(of=CvLinkCheck, skip_locked=True)
        ).first()
        if row is None:
            return False
        run, candidate = row
        if run.research["status"] == "running":
            # Never silently restart an interrupted investigation with a fresh budget.
            run.research = run.research | {
                "status": "failed",
                "error": "Research interrupted. Please retry.",
            }
            run.research_until = None
            return True
        payload, _ = match_inputs(db, candidate)
        path, company_id, candidate_id = (
            candidate.storage_path,
            candidate.company_id,
            candidate.id,
        )
        links = run.links or []
        lease = db.scalar(select(func.now())) + LEASE
        run.research_until = lease
        used = search_count(run.research)
        run.research = {
            "status": "running",
            "stage": "reading",
            "actions": [],
            "searches": used,
        }

    actions = []

    def publish(**values):
        with Session(engine) as db, db.begin():
            saved = db.scalar(
                update(CvLinkCheck)
                .where(
                    CvLinkCheck.candidate_id == candidate_id,
                    CvLinkCheck.research_until == lease,
                )
                .values(
                    research={"actions": actions, **activity.data(), **values},
                    research_until=lease if values["status"] == "running" else None,
                )
                .returning(CvLinkCheck.candidate_id)
            )
            if saved is None:
                raise Cancelled

    activity = Activity(used, lambda stage: publish(status="running", stage=stage))

    def progress(stage):
        if stage in ("search", "read", "browse", "check"):
            actions.append(stage)
        publish(status="running", stage=stage)

    try:
        try:
            with cv_storage.open_cv_storage() as storage:
                cv = "\n".join(extract_cv_text(storage.download(path)))
            inputs = {
                "cv": cv,
                "profile": payload["candidate_profile"],
                "job_description": payload["job_description"],
                "link_health": links,
            }
            with (
                account_for(candidate_id=candidate_id),
                httpx.Client(timeout=15, trust_env=False) as client,
            ):
                result = investigate(
                    clients,
                    company_id,
                    inputs,
                    ResearchTools(BrowsingTools(client), links, activity),
                    progress,
                )
        except (Cancelled, SQLAlchemyError):
            raise
        except AiBudgetExceeded:
            publish(
                status="failed",
                error="Company AI budget reached. Retry after the budget resets.",
            )
        except AiUnusableAnswer:
            publish(
                status="failed",
                error="The model returned an incomplete or unreadable response. Check AI processing history for the failed step.",
            )
        except Exception as error:  # noqa: BLE001
            # Provider and page errors may contain private CV text or URLs.
            logger.warning("Evidence research failed: %s", type(error).__name__)
            publish(
                status="failed",
                error="Could not complete research. Check the AI service and retry.",
            )
        else:
            publish(status="done", report=result)
    except Cancelled:
        pass
    return True


def run(stop, clients):
    while not stop.is_set():
        try:
            if not process_one(clients):
                stop.wait(3)
        except SQLAlchemyError as error:
            logger.error("Research queue unavailable: %s", type(error).__name__)
            stop.wait(10)
