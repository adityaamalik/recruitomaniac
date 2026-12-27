"""Run factual CV link checks after matching, independently of hiring decisions."""

import logging
from datetime import timedelta
from itertools import islice
from threading import Event
from typing import TypedDict

from fastapi import HTTPException
from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import cv_storage
from app.cv_links import extract_links
from app.cv_text import CvTextError
from app.database import engine
from app.models import Candidate, CvLinkCheck
from app.public_links import check_link

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 3
# Allow for the storage download and PDF parse as well as three 12-second checks.
BATCH_LEASE = timedelta(minutes=5)


class ValidationState(TypedDict):
    path: str
    links: list[dict] | None


def collect(state: ValidationState):
    with cv_storage.open_cv_storage() as storage:
        return {"links": extract_links(storage.download(state["path"]))}


def check_batch(state: ValidationState):
    # Commit observations between batches so a restart resumes from the last checkpoint.
    links = list(state["links"] or [])
    pending = (i for i, link in enumerate(links) if link["status"] == "pending")
    for i in islice(pending, 3):
        links[i] = links[i] | check_link(links[i]["url"])
    return {"links": links}


builder = StateGraph(ValidationState)
builder.add_node("collect", collect)
builder.add_node("check_batch", check_batch)
builder.add_conditional_edges(
    START, lambda state: "collect" if state["links"] is None else "check_batch"
)
builder.add_edge("collect", "check_batch")
builder.add_edge("check_batch", END)
validation_agent = builder.compile()


def process_one() -> bool:
    with Session(engine) as db, db.begin():
        row = db.execute(
            select(CvLinkCheck, Candidate.storage_path)
            .join(Candidate, Candidate.id == CvLinkCheck.candidate_id)
            .where(
                CvLinkCheck.status == "pending",
                # A row exists only after a published match. Later refreshes do not
                # change the PDF or invalidate its link report.
                or_(
                    CvLinkCheck.claim_until.is_(None),
                    CvLinkCheck.claim_until <= func.now(),
                ),
            )
            .order_by(Candidate.created_at, Candidate.id)
            .limit(1)
            .with_for_update(of=CvLinkCheck, skip_locked=True)
        ).first()
        if row is None:
            return False
        report, path = row
        if report.attempts >= MAX_ATTEMPTS:
            # Even a process exit consumes its attempt when the expired lease is reclaimed.
            report.status, report.claim_until = "failed", None
            return True
        report.attempts += 1
        attempts = report.attempts
        candidate_id, links = report.candidate_id, report.links
        lease = db.scalar(select(func.now())) + BATCH_LEASE
        report.claim_until = lease

    retry_after = None
    try:
        # External tracing would capture CV URLs. The private report is the record.
        with tracing_context(enabled=False):
            links = validation_agent.invoke({"path": path, "links": links})["links"]
        status = (
            "pending" if any(link["status"] == "pending" for link in links) else "done"
        )
        attempts = 0  # Successful checkpoint, including a partial batch.
    except CvTextError:
        status = "failed"
    except Exception as error:  # noqa: BLE001 -- bound failures at the job boundary
        # Keep raw storage errors and candidate URLs out of logs. Permanent input
        # errors can be retried manually. Transient or unexpected failures back off.
        logger.warning("Link validation batch failed: %s", type(error).__name__)
        transient = not isinstance(error, HTTPException) or error.status_code >= 500
        status = "pending" if transient and attempts < MAX_ATTEMPTS else "failed"
        if status == "pending":
            retry_after = func.now() + timedelta(seconds=30 * attempts)

    with Session(engine) as db, db.begin():
        db.execute(
            update(CvLinkCheck)
            .where(
                CvLinkCheck.candidate_id == candidate_id,
                CvLinkCheck.claim_until == lease,
            )
            .values(
                status=status,
                links=links,
                attempts=attempts,
                claim_until=retry_after,
                checked_at=func.now() if status == "done" else None,
            )
        )
    return True


def run(stop: Event):
    while not stop.is_set():
        try:
            if not process_one():
                stop.wait(1)
        except SQLAlchemyError as error:
            logger.error("Validation queue unavailable: %s", type(error).__name__)
            stop.wait(10)
