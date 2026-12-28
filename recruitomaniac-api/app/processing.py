"""Read durable processing stages without mistaking a model reply for completion."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.live_match import snapshot
from app.models import AiCall, Candidate

PROFILE_LEASE = timedelta(hours=1)
MATCH_LEASE = timedelta(minutes=30)
# One local provider attempt can take five minutes. A longer silence is a
# possible interruption, not proof that the model or worker has stopped.
PROGRESS_SILENCE = timedelta(minutes=6)


def processing_status(db: Session, candidate: Candidate) -> dict:
    now = datetime.now(UTC)
    reading = candidate.profile_status != "done"
    state = candidate.profile_status if reading else candidate.match_status
    lease = candidate.profile_claim_until if reading else candidate.match_claim_until
    feature = "candidate_profile" if reading else "candidate_match"
    duration = PROFILE_LEASE if reading else MATCH_LEASE
    query = select(AiCall).where(
        AiCall.candidate_id == candidate.id,
        AiCall.company_id == candidate.company_id,
        AiCall.feature == feature,
    )
    if state == "pending":
        if lease is None or candidate.budget_paused_at_step:
            call = None
        else:
            # A previous failed read is history, not the current retry's stage.
            call = db.scalar(
                query.where(AiCall.created_at >= lease - duration)
                .order_by(AiCall.created_at.desc(), AiCall.id.desc())
                .limit(1)
            )
    else:
        call = db.scalar(
            query.order_by(AiCall.created_at.desc(), AiCall.id.desc()).limit(1)
        )

    updated = (
        (call.created_at + timedelta(milliseconds=call.duration_ms)) if call else None
    )
    if updated is None and lease and not candidate.budget_paused_at_step:
        updated = lease - duration
    live = None
    if not reading and state == "pending" and call and lease and lease > now:
        current = snapshot(call.id)
        if current:
            updated = current["updated"]
        live = {
            "model": call.model.split("@")[0],
            "attempt": call.attempt,
            "repair": call.step == "repair match",
            "started_at": call.created_at,
            **(
                current or {"stage": "processing" if not call.succeeded else "checking"}
            ),
        }
    delayed = state == "pending" and bool(updated and now - updated > PROGRESS_SILENCE)
    completed = 1 if reading else 3
    if reading and call:
        completed = 2
    phase = "queued" if reading else "waiting_for_match"
    message = (
        "Waiting for a worker to read the PDF."
        if reading
        else "The profile is ready. Waiting for matching."
    )
    if lease and state == "pending":
        phase = "reading_pdf" if reading else "matching"
        message = (
            "Reading text from the PDF."
            if reading
            else "Comparing profile evidence with job requirements."
        )
    if not reading and state == "pending" and call and call.step == "repair match":
        message = "Checking a corrected match against the job requirements and profile evidence."
    if reading and call:
        phase = "building_profile"
        message = "Building and validating the candidate profile."
        if (call.step or "").startswith("inspect CV pages"):
            phase = "inspecting_pages"
            message = "Inspecting CV pages for employment and skills evidence."
        elif (call.step or "").startswith(
            "repair"
        ) or call.validation == "needs correction":
            phase = "correcting_profile"
            message = (
                "The model's answer needs correction before the profile can be saved."
            )
    if candidate.budget_paused_at_step:
        phase = "paused"
        completed = 2 if reading else 3
        message = "Waiting for company AI budget. The worker will retry automatically."
        delayed = False
    elif state == "failed":
        phase = "failed"
        message = (
            candidate.profile_error
            if reading
            else "Matching failed. Open the match report to retry."
        )
        delayed = False
    elif candidate.profile_status == candidate.match_status == "done":
        phase, completed, message = (
            "complete",
            4,
            "The profile and job match are ready.",
        )
    elif state == "pending" and lease and lease <= now:
        phase = "recovering"
        message = (
            "The previous processing claim expired. Waiting for a worker to resume."
        )
    elif delayed:
        message = "No recent progress has been recorded. Processing may have been interrupted."

    return {
        "phase": phase,
        "live_match": live if phase == "matching" else None,
        "completed_steps": completed,
        "message": message,
        "delayed": delayed,
        "last_update": updated,
        "recovery_at": lease if state == "pending" and lease else None,
        "finished": state == "failed" or phase == "complete",
    }
