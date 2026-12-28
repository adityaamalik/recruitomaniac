"""Run with python -m app.profile_worker alongside the API."""

import logging
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Event, Thread

from fastapi import HTTPException
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import claim_worker, match_worker, retention, validation_worker
from app.ai.budget import account_for
from app.ai.candidate_profile import build_profile
from app.ai.client import AiBudgetExceeded, AiClients, AiError, get_ai_clients
from app.ai.cv_agent import build_agent_profile
from app.ai.runtime import processing_model
from app.config import settings
from app.cv_storage import read_stored_pages
from app.cv_text import CvTextError
from app.database import engine
from app.models import Candidate
from app.processing import PROFILE_LEASE

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Claim:
    id: uuid.UUID
    company_id: uuid.UUID
    path: str
    until: datetime


def claim_next() -> Claim | None:
    with Session(engine) as db, db.begin():
        row = db.scalar(
            select(Candidate)
            .where(
                Candidate.profile_status == "pending",
                or_(
                    Candidate.profile_claim_until.is_(None),
                    Candidate.profile_claim_until <= func.now(),
                ),
            )
            .order_by(Candidate.created_at, Candidate.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if row is None:
            return None
        # Release the DB connection before storage or inference. A crashed worker's
        # claim expires; its stale result cannot overwrite a later worker's result.
        until = db.scalar(select(func.now())) + PROFILE_LEASE
        row.profile_claim_until = until
        return Claim(row.id, row.company_id, row.storage_path, until)


def process_one(clients: AiClients) -> bool:
    claim = claim_next()
    if claim is None:
        return False

    retry_at = None
    try:
        pages = read_stored_pages(claim.path)
        with account_for(candidate_id=claim.id):
            reader = (
                build_agent_profile
                if settings.cv_profile_agent_enabled
                else build_profile
            )
            answer = reader(clients, pages, claim.company_id, model=processing_model())
        values = {
            "profile_status": "done",
            "profile": answer.output.model_dump(mode="json"),
            "profile_call_id": answer.call_id,
        }
    except AiBudgetExceeded:
        retry_at = datetime.now(UTC) + timedelta(hours=1)
        values = {"budget_paused_at_step": "profile"}
    except (CvTextError, AiError) as error:
        values = {"profile_status": "failed", "profile_error": str(error)}
    except HTTPException as error:
        values = {"profile_status": "failed", "profile_error": str(error.detail)}
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        # A provider/protocol error must not strand the rest of the queue or log CV data.
        logger.error("Unexpected profile read error: %s", type(error).__name__)
        values = {
            "profile_status": "failed",
            "profile_error": "Could not finish reading the CV.",
        }

    with Session(engine) as db, db.begin():
        db.execute(
            update(Candidate)
            .where(
                Candidate.id == claim.id, Candidate.profile_claim_until == claim.until
            )
            .values(
                profile_claim_until=retry_at,
                **({"budget_paused_at_step": None} | values),
            )
        )
    return True


def run_profiles(stop: Event, clients: AiClients):
    next_cleanup = datetime.now(UTC)
    while not stop.is_set():
        try:
            now = datetime.now(UTC)
            if now >= next_cleanup:
                _, failures = retention.sweep(apply=True, now=now)
                next_cleanup = now + (
                    timedelta(hours=1) if failures else timedelta(days=1)
                )
            read_cv = process_one(clients)
            matched = match_worker.process_one(clients)
            if not read_cv and not matched:
                stop.wait(1)
        except (
            SQLAlchemyError,
            HTTPException,
            ValueError,
            TypeError,
            KeyError,
        ) as error:
            logger.error("Candidate processing unavailable: %s", type(error).__name__)
            stop.wait(10)


def run(stop: Event, clients: AiClients):
    # Both the API lifespan and standalone worker use separate queues. Checking
    # a candidate's websites must never delay another candidate's profile or match.
    validation = Thread(target=validation_worker.run, args=(stop,), daemon=True)
    validation.start()
    research = Thread(target=claim_worker.run, args=(stop, clients), daemon=True)
    research.start()
    try:
        run_profiles(stop, clients)
    finally:
        stop.set()
        validation.join(timeout=1)
        research.join(timeout=1)


@asynccontextmanager
async def lifespan(app):
    if not settings.candidate_worker_enabled:
        yield
        return
    stop = Event()
    # DB leases coordinate replicas and survive restarts. Inference stays off the
    # request thread so applying returns as soon as the PDF and row are saved.
    thread = Thread(target=run, args=(stop, get_ai_clients()), daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        # A provider may be mid-call. Its durable lease can be recovered after
        # restart if the process exits before that request finishes.
        thread.join(timeout=1)


def main():
    run(Event(), get_ai_clients())


if __name__ == "__main__":
    main()
