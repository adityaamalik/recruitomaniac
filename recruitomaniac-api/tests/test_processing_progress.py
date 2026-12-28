from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.database import engine
from app.models import AiCall, Candidate
from app.processing import PROFILE_LEASE
from tests.helpers import client, log_in
from tests.test_candidate_profile import PROFILE
from tests.test_cv_text import SKILLS, make_pdf
from tests.test_profile_worker import intake, recruiter_upload  # noqa: F401


def test_progress_tracks_repairs_delay_and_completion_without_cross_company_access(
    intake,  # noqa: F811
):
    owner, _ = intake
    candidate_id = recruiter_upload(intake, make_pdf(SKILLS))
    url = f"/recruiter/candidates/{candidate_id}/processing"
    assert client.get(url).status_code == 401
    assert client.get(url, headers=log_in("owner@other.example")).status_code == 404

    def progress():
        response = client.get(url, headers=owner)
        assert (
            response.status_code == 200
            and response.headers["cache-control"] == "private, no-store"
        )
        assert "profile" not in response.json()
        return response.json()

    assert progress()["phase"] == "queued"
    started = datetime.now(UTC)
    with Session(engine) as db, db.begin():
        row = db.get(Candidate, candidate_id)
        row.profile_claim_until = started + PROFILE_LEASE
    assert progress()["phase"] == "reading_pdf"
    with Session(engine) as db, db.begin():
        row = db.get(Candidate, candidate_id)
        call = AiCall(
            company_id=row.company_id,
            candidate_id=row.id,
            feature="candidate_profile",
            model="qwen3.5:latest",
            provider="ollama",
            prompt_version="candidate_profile.v3",
            attempt=1,
            step="inspect CV pages",
            succeeded=False,
            error="Awaiting provider",
            duration_ms=0,
        )
        db.add(call)
        db.flush()
        call_id = call.id
    assert progress()["phase"] == "inspecting_pages"
    with Session(engine) as db, db.begin():
        db.get(AiCall, call_id).step = "read profile"
    assert progress()["phase"] == "building_profile"
    assert progress()["completed_steps"] == 2

    with Session(engine) as db, db.begin():
        call = db.get(AiCall, call_id)
        call.succeeded, call.error, call.validation = True, None, "needs correction"
    assert progress()["phase"] == "correcting_profile"
    assert not progress()["finished"]
    with Session(engine) as db, db.begin():
        call = db.get(AiCall, call_id)
        call.created_at = started - timedelta(minutes=10)
        db.get(Candidate, candidate_id).profile_claim_until = (
            started - timedelta(minutes=11) + PROFILE_LEASE
        )
    delayed = progress()
    assert delayed["delayed"] and delayed["recovery_at"] and not delayed["finished"]

    with Session(engine) as db, db.begin():
        db.get(Candidate, candidate_id).profile_claim_until = started - timedelta(
            seconds=1
        )
    assert progress()["phase"] == "recovering"

    with Session(engine) as db, db.begin():
        row = db.get(Candidate, candidate_id)
        row.profile_claim_until = None
    assert progress()["phase"] == "queued"  # Ignore stale trace from the old attempt.

    with Session(engine) as db, db.begin():
        row = db.get(Candidate, candidate_id)
        row.profile_status, row.profile_error = "failed", "Could not read the CV."
    assert progress()["phase"] == "failed" and progress()["finished"]

    with Session(engine) as db, db.begin():
        row = db.get(Candidate, candidate_id)
        row.profile_status, row.profile_error = "done", None
        row.profile, row.profile_call_id = PROFILE, call_id
    assert progress()["phase"] == "waiting_for_match"
    with Session(engine) as db, db.begin():
        row = db.get(Candidate, candidate_id)
        row.match_claim_until = started + timedelta(minutes=30)
    assert progress()["phase"] == "matching"

    with Session(engine) as db, db.begin():
        row = db.get(Candidate, candidate_id)
        row.match_status, row.match_claim_until = "done", None
        row.match_result, row.match_call_id = {"score": 0, "findings": []}, call_id
    assert progress()["phase"] == "complete" and progress()["completed_steps"] == 4


def test_budget_pause_is_not_displayed_as_an_active_read(intake):  # noqa: F811
    owner, _ = intake
    candidate_id = recruiter_upload(intake, make_pdf(SKILLS))
    with Session(engine) as db, db.begin():
        row = db.get(Candidate, candidate_id)
        row.budget_paused_at_step = "profile"
        row.profile_claim_until = datetime.now(UTC) + timedelta(hours=1)
    result = client.get(
        f"/recruiter/candidates/{candidate_id}/processing", headers=owner
    ).json()
    assert (
        result["phase"] == "paused"
        and result["completed_steps"] == 2
        and not result["delayed"]
    )


def test_match_preview_is_scoped_checked_and_removed_on_retry(intake):  # noqa: F811
    import json

    import pytest

    from app.ai.live_match import snapshot, track_match
    from app.ai.matching import preview_items
    from app.processing import MATCH_LEASE

    owner, _ = intake
    candidate_id = recruiter_upload(intake, make_pdf(SKILLS))
    url = f"/recruiter/candidates/{candidate_id}/processing"
    with Session(engine) as db, db.begin():
        row = db.get(Candidate, candidate_id)
        profile_call = AiCall(
            company_id=row.company_id,
            candidate_id=row.id,
            feature="candidate_profile",
            model="qwen3.5:latest",
            provider="ollama",
            prompt_version="candidate_profile.v3",
            attempt=1,
            succeeded=True,
            duration_ms=10,
        )
        db.add(profile_call)
        db.flush()
        row.profile_status, row.profile, row.profile_call_id = (
            "done",
            PROFILE,
            profile_call.id,
        )
        row.match_claim_until = profile_call.created_at + MATCH_LEASE
        call = AiCall(
            company_id=row.company_id,
            candidate_id=row.id,
            feature="candidate_match",
            model="qwen3.5:latest@digest",
            provider="ollama",
            prompt_version="candidate_match.v3",
            attempt=2,
            step="repair match",
            succeeded=False,
            error="Awaiting provider",
            duration_ms=0,
        )
        db.add(call)
        db.flush()
        call_id = call.id

    def live():
        return client.get(url, headers=owner).json()["live_match"]

    payload = {
        "job_description": {"requirements": ["SQL", "Python"]},
        "candidate_profile": {"skills": ["SQL"]},
    }
    item = {
        "requirement_index": 0,
        "status": "matched",
        "reason": "SQL is listed.",
        "evidence": ["SQL"],
    }
    with (
        pytest.raises(TimeoutError),
        track_match(call_id, 2, lambda text: preview_items(text, payload)) as receive,
    ):
        receive("", True)
        assert live()["stage"] == "thinking" and live()["repair"]
        receive('{"findings":[', False)
        assert live()["items"] == []
        receive(json.dumps(item) + ',{"requirement_index":1,', False)
        current = live()
        assert current["attempt"] == 2 and current["model"] == "qwen3.5:latest"
        assert current["items"] == [
            {"requirement": "SQL", "status": "matched", "reason": "SQL is listed."}
        ]
        assert client.get(url, headers=log_in("owner@other.example")).status_code == 404
        receive(
            '"status":"matched","reason":"Unverified","evidence":["invented"]}', False
        )
        assert "Unverified" not in str(live())
        raise TimeoutError
    assert snapshot(call_id) is None
    assert "items" not in live()
