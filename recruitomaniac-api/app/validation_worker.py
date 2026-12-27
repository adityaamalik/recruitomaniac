"""Run factual CV link checks after matching, independently of hiring decisions."""

from datetime import timedelta
from itertools import islice
from typing import TypedDict

from fastapi import HTTPException
from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app import cv_storage
from app.cv_links import extract_links
from app.cv_text import CvTextError
from app.database import engine
from app.models import Candidate, CvLinkCheck
from app.public_links import check_link


class ValidationState(TypedDict):
    path: str
    links: list[dict] | None


def collect(state: ValidationState):
    with cv_storage.open_cv_storage() as storage:
        return {"links": extract_links(storage.download(state["path"]))}


def check_batch(state: ValidationState):
    # Yield to the profile/match queue between batches. A long CV still gets all
    # its links checked; committed observations survive worker restarts.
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
                Candidate.match_status == "done",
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
        run, path = row
        candidate_id, links = run.candidate_id, run.links
        lease = db.scalar(select(func.now())) + timedelta(minutes=5)
        run.claim_until = lease

    try:
        # External tracing would capture CV URLs. The private report is the record.
        with tracing_context(enabled=False):
            links = validation_agent.invoke({"path": path, "links": links})["links"]
        status = (
            "pending" if any(link["status"] == "pending" for link in links) else "done"
        )
    except (CvTextError, HTTPException):
        status = "failed"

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
                claim_until=None,
                checked_at=func.now() if status == "done" else None,
            )
        )
    return True
