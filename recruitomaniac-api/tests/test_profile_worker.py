import uuid
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import cv_storage, cv_uploads, profile_worker
from app.database import engine
from app.models import AiCall, Candidate
from tests.helpers import local_ollama, log_in, ollama_reply
from tests.test_applications import submit
from tests.test_candidate_profile import PROFILE
from tests.test_candidate_uploads import FakeStorage, upload
from tests.test_cv_text import IMAGE_ONLY, SKILLS, make_pdf
from tests.test_openings import publish, ready_job


@pytest.fixture
def intake(monkeypatch, empty_tables):
    storage = FakeStorage()
    monkeypatch.setattr(cv_storage, "open_cv_storage", lambda: nullcontext(storage))
    monkeypatch.setattr(cv_uploads, "open_cv_storage", lambda: nullcontext(storage))
    owner = log_in("owner@acme.de")
    job = ready_job(owner)
    return owner, job


def recruiter_upload(intake, document):
    owner, job = intake
    resp = upload((f"/recruiter/jobs/{job['id']}/candidates", owner), document)
    assert resp.status_code == 201
    return uuid.UUID(resp.json()[0]["id"])


@pytest.mark.parametrize("agent", [False, True])
def test_worker_profiles_both_upload_paths(
    intake, fake_ai, fake_ollama, monkeypatch, agent
):
    from app.config import settings
    from tests.helpers import client

    monkeypatch.setattr(settings, "cv_profile_agent_enabled", agent)
    owner, job = intake
    document = make_pdf(
        SKILLS + b" BT /F1 10 Tf 20 85 Td (Project: SQL importer) Tj "
        b"0 -15 Td (Certification: SQL Analyst) Tj 0 -15 Td (Cut latency by 30%) Tj ET"
    )
    profile = PROFILE | {
        "projects": ["SQL importer"],
        "certifications": ["SQL Analyst"],
        "accomplishments": ["Cut latency by 30%"],
    }
    recruiter_upload(intake, document)
    opening = publish(owner, job, ["willing_to_relocate"]).json()["id"]
    submission = uuid.uuid4()
    assert submit(opening, submission=submission, document=document).status_code == 204
    assert submit(opening, submission=submission, document=document).status_code == 204
    requests = fake_ollama(local_ollama(ollama_reply(profile), ollama_reply(profile)))
    assert profile_worker.process_one(fake_ai)
    assert profile_worker.process_one(fake_ai)
    assert not profile_worker.process_one(fake_ai)
    assert sum(r.method == "POST" for r in requests) == 2
    with Session(engine) as db:
        for row in db.scalars(select(Candidate)):
            expected = profile | ({"skill_pages": {"SQL": [1]}} if agent else {})
            assert row.profile_status == "done" and row.profile == expected
            assert (
                client.get(
                    f"/recruiter/candidates/{row.id}/profile", headers=owner
                ).json()["profile"]
                == expected
            )
            call = db.get(AiCall, row.profile_call_id)
            assert call.company_id == row.company_id
            assert (call.model, call.prompt_version) == (
                "qwen3.5:latest@" + "a" * 64,
                "candidate_profile.v6" if agent else "candidate_profile.v5",
            )


def test_failed_scan_keeps_original_candidate(intake, fake_ai):
    id_ = recruiter_upload(intake, make_pdf(IMAGE_ONLY))
    assert profile_worker.process_one(fake_ai)
    with Session(engine) as db:
        row = db.get(Candidate, id_)
        assert (
            row.profile_status == "failed"
            and row.profile is None
            and row.status == "new"
        )
        assert "no readable text" in row.profile_error
        assert db.scalar(select(AiCall.id)) is None


def test_abandoned_claim_is_recovered_and_stale_result_discarded(
    intake, fake_ai, fake_ollama, monkeypatch
):
    id_ = recruiter_upload(intake, make_pdf(SKILLS))
    fake_ollama(local_ollama(ollama_reply(PROFILE)))
    first = profile_worker.claim_next()
    assert profile_worker.claim_next() is None
    with Session(engine) as db, db.begin():
        db.get(Candidate, id_).profile_claim_until = datetime.now(UTC) - timedelta(
            seconds=1
        )
    second = profile_worker.claim_next()
    assert second.id == first.id and second.until != first.until
    monkeypatch.setattr(profile_worker, "claim_next", lambda: first)
    profile_worker.process_one(fake_ai)
    with Session(engine) as db:
        row = db.get(Candidate, id_)
        assert (
            row.profile_status == "pending" and row.profile_claim_until == second.until
        )


def test_recruiter_can_retry_and_inspect_only_company_profiles(
    intake, fake_ai, fake_ollama
):
    from tests.helpers import client, ollama_error

    id_ = recruiter_upload(intake, make_pdf(SKILLS))
    url = f"/recruiter/candidates/{id_}/profile"
    colleague = log_in("colleague@acme.de")
    foreign = log_in("owner@other.de")
    for method, suffix in [(client.get, ""), (client.post, "/retry")]:
        assert method(url + suffix).status_code == 401
        assert method(url + suffix, headers=foreign).status_code == 404
        assert (
            method(
                f"/recruiter/candidates/{uuid.uuid4()}/profile" + suffix,
                headers=colleague,
            ).status_code
            == 404
        )

    requests = fake_ollama(local_ollama(ollama_error(404), ollama_reply(PROFILE)))
    assert client.get(url, headers=colleague).json()["profile_status"] == "pending"
    profile_worker.process_one(fake_ai)
    failed = client.get(url, headers=colleague).json()
    assert failed["profile_status"] == "failed" and failed["profile_error"]
    assert client.post(url + "/retry", headers=foreign).status_code == 404
    for _ in range(2):
        pending = client.post(url + "/retry", headers=colleague).json()
        assert pending == {
            "profile_status": "pending",
            "profile_error": None,
            "profile": None,
        }
    profile_worker.process_one(fake_ai)
    response = client.get(url, headers=colleague)
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json() == {
        "profile_status": "done",
        "profile_error": None,
        "profile": PROFILE,
    }
    assert client.post(url + "/retry", headers=colleague).json() == response.json()
    assert not profile_worker.process_one(fake_ai)
    assert sum(r.method == "POST" for r in requests) == 2


@pytest.mark.parametrize("agent", [False, True])
def test_retry_existing_date_failure_keeps_profile_and_allows_matching(
    agent,
    monkeypatch,
    intake,
    fake_ai,
    fake_ollama,
):
    from app import match_worker
    from app.config import settings
    from tests.helpers import client
    from tests.test_candidate_profile import employment

    monkeypatch.setattr(settings, "cv_profile_agent_enabled", agent)
    owner, job = intake
    candidate_id = recruiter_upload(intake, make_pdf(SKILLS))
    with Session(engine) as db, db.begin():
        row = db.get(Candidate, candidate_id)
        row.profile_status = "failed"
        row.profile_error = "The profile still failed validation. work_history[1] ends before it starts."
    base = f"/recruiter/candidates/{candidate_id}"
    assert (
        client.post(base + "/profile/retry", headers=owner).json()["profile_status"]
        == "pending"
    )
    proposal = PROFILE | {"work_history": [employment("2024", "2020")]}
    findings = {
        "findings": [
            {"requirement_index": i, "supported": False, "evidence": []}
            for i in range(len(job["description"]["requirements"]))
        ]
    }
    fake_ollama(
        local_ollama(
            *(ollama_reply(proposal) for _ in range(3)), ollama_reply(findings)
        )
    )
    assert profile_worker.process_one(fake_ai)
    with Session(engine) as db, db.begin():
        db.get(Candidate, candidate_id).match_status = "failed"
    assert (
        client.post(base + "/match/retry", headers=owner).json()["status"] == "pending"
    )
    assert match_worker.process_one(fake_ai)
    report = client.get(base + "/profile", headers=owner).json()
    assert report["profile_status"] == "done" and report["profile_error"] is None
    assert (
        "Dates have been omitted"
        in report["profile"]["work_history"][0]["date_warning"]
    )
    assert client.get(base + "/match", headers=owner).json()["status"] == "done"
