"""Company-private AI accounting. Only attempt metadata is exposed."""

import uuid

from fastapi import APIRouter, Response
from sqlalchemy import func, or_, select

from app.accounts import LoggedInUser
from app.ai.budget import allowance, month_start, reserved_or_spent
from app.database import DbSession
from app.models import AiCall, Candidate, Job
from app.routes.profiles import company_candidate

router = APIRouter(prefix="/recruiter", tags=["AI usage"])


@router.get("/ai-usage")
def usage(user: LoggedInUser, db: DbSession, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    start = month_start()
    scope = (AiCall.company_id == user.company_id, AiCall.created_at >= start)
    total_cost = func.coalesce(func.sum(AiCall.cost_usd), 0)
    count = func.count(AiCall.id)
    # A worker may still be waiting on the provider. Only completed attempts
    # participate in failure rate or latency.
    completed = AiCall.error.is_distinct_from("Awaiting provider")
    features = []
    for feature, calls, finished, failed, cost, latency in db.execute(
        select(
            AiCall.feature,
            count,
            count.filter(completed),
            count.filter(
                completed,
                or_(
                    AiCall.succeeded.is_(False), AiCall.validation == "needs correction"
                ),
            ),
            total_cost,
            func.avg(AiCall.duration_ms).filter(completed),
        )
        .where(*scope)
        .group_by(AiCall.feature)
        .order_by(AiCall.feature)
    ):
        features.append(
            {
                "feature": feature,
                "calls": calls,
                "completed": finished,
                "cost_usd": cost,
                "failure_rate": failed / finished if finished else None,
                "average_duration_ms": round(latency) if latency is not None else None,
            }
        )

    # Legacy rows link from the saved job/profile to its final call. Earlier
    # unlinked retries still count towards the company totals.
    old_candidate = (
        select(Candidate.id)
        .where(
            Candidate.company_id == user.company_id,
            or_(
                Candidate.profile_call_id == AiCall.id,
                Candidate.match_call_id == AiCall.id,
            ),
        )
        .limit(1)
        .correlate(AiCall)
        .scalar_subquery()
    )
    candidate_id = func.coalesce(AiCall.candidate_id, old_candidate)
    old_job = (
        select(Job.id)
        .where(Job.company_id == user.company_id, Job.ai_call_id == AiCall.id)
        .order_by(Job.created_at, Job.id)
        .limit(1)
        .correlate(AiCall)
        .scalar_subquery()
    )
    job_id = func.coalesce(AiCall.job_id, Candidate.job_id, old_job)

    attribution = (
        select(
            AiCall.cost_usd.label("cost"),
            candidate_id.label("candidate_id"),
            job_id.label("job_id"),
        )
        .select_from(AiCall)
        .outerjoin(Candidate, Candidate.id == candidate_id)
        .where(*scope)
        .subquery()
    )

    def grouped(column, entity, label):
        totals = (
            select(
                column.label("id"),
                func.count().label("calls"),
                func.coalesce(func.sum(attribution.c.cost), 0).label("cost"),
            )
            .where(column.is_not(None))
            .group_by(column)
            .subquery()
        )
        query = (
            select(totals, label)
            .join(entity, entity.id == totals.c.id)
            .where(entity.company_id == user.company_id)
            .order_by(label, totals.c.id)
        )
        return [
            {"id": id_, "label": title, "calls": calls, "cost_usd": cost}
            for id_, calls, cost, title in db.execute(query)
        ]

    return {
        "month_start": start,
        "budget_usd": allowance(user.company),
        "committed_usd": reserved_or_spent(db, user.company_id),
        "features": features,
        "jobs": grouped(attribution.c.job_id, Job, Job.description["title"].astext),
        "candidates": grouped(
            attribution.c.candidate_id,
            Candidate,
            func.coalesce(
                Candidate.application["name"].astext,
                Candidate.profile["name"].astext,
                Candidate.original_filename,
            ),
        ),
    }


@router.get("/candidates/{candidate_id}/ai-trace")
def trace(
    candidate_id: uuid.UUID, user: LoggedInUser, db: DbSession, response: Response
):
    row = company_candidate(candidate_id, user, db)
    response.headers["Cache-Control"] = "private, no-store"
    calls = db.scalars(
        select(AiCall)
        .where(
            AiCall.company_id == user.company_id,
            or_(
                AiCall.candidate_id == row.id,
                AiCall.id.in_([row.profile_call_id, row.match_call_id]),
            ),
        )
        .order_by(AiCall.created_at, AiCall.attempt, AiCall.id)
    )
    return [
        {
            "id": c.id,
            "feature": c.feature,
            "step": c.step or c.feature,
            "validation": c.validation,
            "attempt": c.attempt,
            "model": c.model,
            "prompt_version": c.prompt_version,
            "input_tokens": c.input_tokens,
            "output_tokens": c.output_tokens,
            "cost_usd": c.cost_usd,
            "duration_ms": c.duration_ms,
            "outcome": "pending"
            if c.error == "Awaiting provider"
            else "succeeded"
            if c.succeeded
            else "failed",
        }
        for c in calls
    ]
