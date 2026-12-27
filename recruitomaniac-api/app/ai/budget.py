"""Reserve a worst-case token charge under a short company lock before inference."""

import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_CEILING, Decimal

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.config import settings
from app.database import engine
from app.models import AiCall, Candidate, Company


@dataclass(frozen=True)
class Scope:
    operation_id: uuid.UUID
    candidate_id: uuid.UUID | None
    job_id: uuid.UUID | None


scope: ContextVar[Scope | None] = ContextVar("ai_budget_scope", default=None)


@contextmanager
def account_for(*, candidate_id=None, job_id=None):
    token = scope.set(Scope(uuid.uuid4(), candidate_id, job_id))
    try:
        yield
    finally:
        scope.reset(token)


def month_start():
    return datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def allowance(company):
    return (
        company.monthly_ai_budget_usd
        if company.monthly_ai_budget_usd is not None
        else settings.monthly_ai_budget_usd
    )


def reserved_or_spent(db, company_id):
    return db.scalar(
        select(
            func.coalesce(
                func.sum(func.coalesce(AiCall.cost_usd, AiCall.reserved_usd, 0)), 0
            )
        ).where(AiCall.company_id == company_id, AiCall.created_at >= month_start())
    )


def reserve(call, upper, step):
    from app.ai.client import AiBudgetExceeded, AiUnavailable

    context = scope.get()
    if context is None:
        return None  # Standalone evals have their own per-run meter.
    if upper is None:
        raise AiUnavailable(
            "Set a token price for this model before using the company budget."
        )
    upper = upper.quantize(Decimal("0.000001"), rounding=ROUND_CEILING)
    with Session(engine) as db, db.begin():
        company = db.get(Company, call["company_id"], with_for_update=True)
        spent = reserved_or_spent(db, company.id)
        if spent >= allowance(company) or spent + upper > allowance(company):
            raise AiBudgetExceeded(
                "The company's monthly AI budget cannot cover this call. Queued work will retry automatically."
            )
        job_id = context.job_id
        if context.candidate_id:
            candidate = db.scalar(
                select(Candidate).where(
                    Candidate.id == context.candidate_id,
                    Candidate.company_id == company.id,
                )
            )
            if candidate is None:
                raise AiUnavailable("The candidate is no longer available.")
            job_id = candidate.job_id
        pending = AiCall(
            **call,
            candidate_id=context.candidate_id,
            job_id=job_id,
            step=step,
            operation_id=context.operation_id,
            reserved_usd=upper,
            succeeded=False,
            error="Awaiting provider",
            duration_ms=0,
        )
        db.add(pending)
        db.flush()
        return pending.id


def note_step(call_id: uuid.UUID, step: str) -> None:
    if scope.get() is not None:
        with Session(engine) as db, db.begin():
            db.execute(update(AiCall).where(AiCall.id == call_id).values(step=step))


def note_validation(call_id, valid):
    if scope.get() is not None:
        with Session(engine) as db, db.begin():
            db.execute(
                update(AiCall)
                .where(AiCall.id == call_id)
                .values(validation="passed" if valid else "needs correction")
            )
