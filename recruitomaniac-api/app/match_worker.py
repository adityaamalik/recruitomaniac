"""Process one completed profile at a time alongside the profile worker."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.ai.budget import account_for
from app.ai.client import AiBudgetExceeded, AiClients, AiError
from app.ai.matching import compare, match_key, matching_input
from app.database import engine
from app.models import Candidate, CvLinkCheck, Job, Opening
from app.processing import MATCH_LEASE


def match_inputs(db: Session, candidate: Candidate) -> tuple[dict, str]:
    # The applicant responded to a published snapshot. Private edits only
    # affect recruiter uploads tied directly to the saved JD.
    source = (
        db.get(Opening, candidate.opening_id)
        if candidate.opening_id
        else db.get(Job, candidate.job_id)
    )
    description = source.description
    payload = matching_input(description, candidate.profile)
    return payload, match_key(description, payload)


def process_one(clients: AiClients) -> bool:
    with Session(engine) as db, db.begin():
        row = db.scalar(
            select(Candidate)
            .where(
                Candidate.profile_status == "done",
                Candidate.match_status == "pending",
                or_(
                    Candidate.match_claim_until.is_(None),
                    Candidate.match_claim_until <= func.now(),
                ),
            )
            .order_by(Candidate.created_at, Candidate.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if row is None:
            return False
        payload, key = match_inputs(db, row)
        candidate_id, company_id = row.id, row.company_id
        until = db.scalar(select(func.now())) + MATCH_LEASE
        row.match_claim_until = until

    retry_at = None
    try:
        with account_for(candidate_id=candidate_id):
            result, call_id = compare(clients, payload, company_id)
        values = {
            "match_status": "done",
            "match_result": result,
            "match_key": key,
            "match_call_id": call_id,
        }
    except AiBudgetExceeded:
        retry_at = datetime.now(UTC) + timedelta(hours=1)
        values = {"budget_paused_at_step": "match"}
    except AiError:
        # Keep the last complete report while a recruiter retries a failed refresh.
        values = {"match_status": "failed"}
    with Session(engine) as db, db.begin():
        saved = db.scalar(
            update(Candidate)
            .where(Candidate.id == candidate_id, Candidate.match_claim_until == until)
            .returning(Candidate.id)
            .values(
                match_claim_until=retry_at, **({"budget_paused_at_step": None} | values)
            )
        )
        # Queue validation only when this claim actually published a match.
        # Another match for the same immutable CV can reuse its link report.
        if saved and values.get("match_status") == "done":
            db.execute(
                insert(CvLinkCheck)
                .values(candidate_id=saved, research={"status": "pending"})
                .on_conflict_do_nothing()
            )
    return True
