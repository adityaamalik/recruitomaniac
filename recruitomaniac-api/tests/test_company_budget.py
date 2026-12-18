from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import profile_worker
from app.ai import budget
from app.ai import client as ai
from app.database import engine
from app.models import AiCall, Candidate, Company
from tests.helpers import local_ollama, ollama_reply
from tests.test_candidate_profile import PROFILE
from tests.test_cv_text import SKILLS, make_pdf
from tests.test_profile_worker import intake, recruiter_upload  # noqa: F401


def test_overlapping_requests_respect_the_outstanding_reservation(intake):  # noqa: F811
    with Session(engine) as db, db.begin():
        company = db.scalar(select(Company))
        company.monthly_ai_budget_usd = Decimal("0.10")
        company_id = company.id
    call = {
        "company_id": company_id,
        "feature": "test",
        "provider": "gemini",
        "model": "test",
        "prompt_version": "v1",
        "attempt": 1,
    }
    with budget.account_for():
        first = budget.reserve(call, Decimal(".08"), "match")
        with pytest.raises(ai.AiBudgetExceeded):
            budget.reserve(call, Decimal(".03"), "match")
        ai.save_call(
            reservation=first,
            **call,
            succeeded=True,
            error=None,
            cost_usd=Decimal(".01"),
            duration_ms=1,
        )
        assert budget.reserve(call, Decimal(".09"), "match")
        with pytest.raises(ai.AiBudgetExceeded):
            budget.reserve(call, Decimal(".000001"), "match")


def test_budget_pause_preserves_upload_and_resumes_with_trace(
    intake,  # noqa: F811
    fake_ai,
    fake_ollama,
):
    with Session(engine) as db, db.begin():
        db.scalar(select(Company)).monthly_ai_budget_usd = Decimal(0)
    candidate_id = recruiter_upload(intake, make_pdf(SKILLS))
    requests = fake_ollama(
        local_ollama(
            ollama_reply(PROFILE | {"skills": ["Invented"]}), ollama_reply(PROFILE)
        )
    )
    assert profile_worker.process_one(fake_ai)
    assert not profile_worker.process_one(fake_ai)
    assert not any(r.method == "POST" for r in requests)
    with Session(engine) as db, db.begin():
        candidate = db.get(Candidate, candidate_id)
        assert (
            candidate.profile_status == "pending"
            and candidate.budget_paused_at_step == "profile"
        )
        assert candidate.storage_path and db.scalar(select(AiCall.id)) is None
        candidate.profile_claim_until = datetime.now(UTC) - timedelta(seconds=1)
        db.scalar(select(Company)).monthly_ai_budget_usd = Decimal(1)
    assert profile_worker.process_one(fake_ai)
    with Session(engine) as db:
        row = db.get(Candidate, candidate_id)
        assert row.profile_status == "done" and row.budget_paused_at_step is None
        calls = db.scalars(
            select(AiCall)
            .where(AiCall.candidate_id == candidate_id)
            .order_by(AiCall.created_at)
        ).all()
        assert [(c.step, c.validation) for c in calls] == [
            ("read profile", "needs correction"),
            ("repair 1", "passed"),
        ]
        assert all(c.job_id == row.job_id and c.cost_usd == 0 for c in calls)


def test_usage_trace_aggregates_this_month_and_only_the_company(intake):  # noqa: F811
    from tests.helpers import client, log_in

    owner, job = intake
    other = log_in("owner@other.example")
    candidate_id = recruiter_upload(intake, make_pdf(SKILLS))
    with Session(engine) as db, db.begin():
        row = db.get(Candidate, candidate_id)
        shared = {
            "company_id": row.company_id,
            "candidate_id": row.id,
            "job_id": row.job_id,
            "feature": "candidate_match",
            "model": "test",
            "provider": "gemini",
            "prompt_version": "v1",
            "attempt": 1,
        }
        db.add_all(
            [
                AiCall(
                    **shared, succeeded=True, cost_usd=Decimal("0.015"), duration_ms=80
                ),
                AiCall(**shared, succeeded=False, error="429", duration_ms=20),
                AiCall(
                    **shared,
                    succeeded=True,
                    cost_usd=Decimal("0.015"),
                    duration_ms=20,
                    created_at=budget.month_start() - timedelta(days=1),
                ),
            ]
        )
    data = client.get("/recruiter/ai-usage", headers=owner).json()
    assert data["features"] == [
        {
            "feature": "candidate_match",
            "calls": 2,
            "completed": 2,
            "cost_usd": 0.015,
            "failure_rate": 0.5,
            "average_duration_ms": 50,
        }
    ]
    assert data["jobs"] == [
        {
            "id": job["id"],
            "label": job["description"]["title"],
            "calls": 2,
            "cost_usd": 0.015,
        }
    ]
    assert data["candidates"] == [
        {"id": str(candidate_id), "label": "CV.pdf", "calls": 2, "cost_usd": 0.015}
    ]
    assert client.get("/recruiter/ai-usage", headers=other).json()["features"] == []
    path = f"/recruiter/candidates/{candidate_id}/ai-trace"
    assert client.get(path, headers=other).status_code == 404
    response = client.get(path, headers=owner)
    assert response.headers["cache-control"] == "private, no-store"
    assert len(response.json()) == 3 and all(
        "text" not in item for item in response.json()
    )


def test_simultaneous_reservations_cannot_overspend(intake):  # noqa: F811
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    with Session(engine) as db, db.begin():
        company = db.scalar(select(Company))
        company.monthly_ai_budget_usd = Decimal("0.10")
        company_id = company.id
    barrier = Barrier(2)

    def attempt(_):
        call = {
            "company_id": company_id,
            "feature": "candidate_match",
            "model": "test",
            "provider": "gemini",
            "prompt_version": "v1",
            "attempt": 1,
        }
        with budget.account_for():
            barrier.wait(timeout=5)
            try:
                budget.reserve(call, Decimal("0.06"), "match")
                return True
            except ai.AiBudgetExceeded:
                return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(attempt, range(2))) == [False, True]
