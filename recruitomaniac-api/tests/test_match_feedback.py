import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import cv_storage, match_worker, profile_worker, retention
from app.database import engine
from app.models import AiCall, Candidate, Job, MatchFeedback, ReviewedMatch
from tests.helpers import client, local_ollama, log_in, missing_match, ollama_reply
from tests.test_applications import submit
from tests.test_candidate_profile import PROFILE
from tests.test_cv_text import SKILLS, make_pdf
from tests.test_openings import publish
from tests.test_profile_worker import intake, recruiter_upload  # noqa: F401


def run_match(job, fake_ai, fake_ollama):
    answer = missing_match(job["description"]) | {"score": 74}
    fake_ollama(local_ollama(ollama_reply(PROFILE), ollama_reply(answer)))
    assert profile_worker.process_one(fake_ai)
    assert match_worker.process_one(fake_ai)


@pytest.fixture
def matched(intake, fake_ai, fake_ollama):  # noqa: F811
    owner, job = intake
    candidate_id = recruiter_upload(intake, make_pdf(SKILLS))
    run_match(job, fake_ai, fake_ollama)
    url = f"/recruiter/candidates/{candidate_id}/match"
    report = client.get(url, headers=owner).json()
    return owner, url, url + "/" + report["call_id"] + "/feedback", report


def test_edit_feedback_without_changing_report_or_another_reviewers_labels(
    matched, monkeypatch
):
    owner, url, path, report = matched
    teammate = log_in("teammate@acme.de")
    other = log_in("outside@other.de")
    score = {"section": "overall", "assessment": "too_high", "expected_score": 65}
    assert client.put(path, headers=other, json=score).status_code == 404
    assert client.put(path, json=score).status_code == 401
    assert client.put(path, headers=owner, json=score).status_code == 204
    assert client.get(url, headers=teammate).json()["feedback"] == []
    assert client.put(path, headers=teammate, json=score).status_code == 204
    for body in [
        score | {"expected_score": 70, "comment": "  Recheck experience  "},
        {"section": "findings", "position": 0, "assessment": "insufficient_evidence"},
        {
            "section": "findings",
            "position": 1,
            "assessment": "partial",
            "comment": "Project work",
        },
        {"section": "nice_to_have", "position": 0, "assessment": "matched"},
    ]:
        assert client.put(path, headers=owner, json=body).status_code == 204

    response = client.get(url, headers=owner)
    assert response.headers["cache-control"] == "private, no-store"
    saved = response.json()
    assert saved["result"] == report["result"]
    assert (
        client.get(url, headers=teammate).json()["feedback"][0]["expected_score"] == 65
    )
    labels = {(r["section"], r["position"]): r for r in saved["feedback"]}
    assert len(labels) == len(saved["feedback"]) == 4
    assert labels["overall", 0] == score | {
        "position": 0,
        "expected_score": 70,
        "comment": "Recheck experience",
    }
    assert labels["findings", 0]["assessment"] == "insufficient_evidence"
    assert labels["findings", 1]["comment"] == "Project work"
    assert labels["nice_to_have", 0]["assessment"] == "matched"

    with Session(engine) as db:
        snapshot = db.scalars(select(ReviewedMatch)).one()
        assert snapshot.inputs["candidate_profile"] == PROFILE
        assert snapshot.result == report["result"]
        call = db.get(AiCall, snapshot.call_id)
        assert call.prompt_version == "candidate_match.v3" and call.model
        assert db.get(Candidate, snapshot.candidate_id).status == "new"
    monkeypatch.setattr(retention, "open_cv_storage", cv_storage.open_cv_storage)
    assert client.delete(url.removesuffix("/match"), headers=owner).status_code == 204
    with Session(engine) as db:
        assert db.scalar(select(ReviewedMatch)) is None
        assert db.scalar(select(MatchFeedback)) is None


def test_reject_invalid_targets_and_labels(matched):
    owner, _, path, _ = matched
    score = {"section": "overall", "assessment": "too_low"}
    finding = {"section": "findings", "position": 0, "assessment": "matched"}
    for body in [
        score | {"expected_score": value} for value in (101, -1, 0, 74, 80.5, True)
    ] + [
        score | {"assessment": "matched"},
        score | {"comment": "x" * 1001},
        score | {"reviewer_id": str(uuid.uuid4())},
        finding | {"position": -1},
        finding | {"position": 2},
        finding | {"section": "nice_to_have", "position": 1},
        finding | {"assessment": "accurate"},
        finding | {"expected_score": 100},
    ]:
        assert client.put(path, headers=owner, json=body).status_code == 422
    with Session(engine) as db:
        assert db.scalar(select(ReviewedMatch)) is None


@pytest.mark.parametrize(
    "score,invalid,valid", [(0, "too_high", "too_low"), (100, "too_low", "too_high")]
)
def test_rating_without_expected_score_respects_scale(matched, score, invalid, valid):
    owner, _, path, report = matched
    with Session(engine) as db, db.begin():
        db.scalar(select(Candidate)).match_result = report["result"] | {"score": score}

    body = {"section": "overall", "assessment": invalid}
    assert client.put(path, headers=owner, json=body).status_code == 422
    body["assessment"] = valid
    assert client.put(path, headers=owner, json=body).status_code == 204


def test_stale_pending_and_replaced_matches_cannot_receive_old_reviews(
    matched, fake_ai, fake_ollama
):
    owner, url, path, report = matched
    body = {"section": "overall", "assessment": "accurate"}
    assert client.put(path, headers=owner, json=body).status_code == 204
    with Session(engine) as db, db.begin():
        job = db.scalar(select(Job))
        job.description = updated = job.description | {
            "requirements": ["New requirement"]
        }
    assert "call_id" not in client.get(url, headers=owner).json()
    assert client.put(path, headers=owner, json=body).status_code == 409
    assert client.post(url + "/retry", headers=owner).json()["status"] == "pending"
    assert client.put(path, headers=owner, json=body).status_code == 409
    fake_ollama(local_ollama(ollama_reply(missing_match(updated))))
    assert match_worker.process_one(fake_ai)
    fresh = client.get(url, headers=owner).json()
    assert fresh["call_id"] != report["call_id"] and fresh["feedback"] == []
    assert client.put(path, headers=owner, json=body).status_code == 409
    with Session(engine) as db:
        snapshot = db.scalars(select(ReviewedMatch)).one()
        assert snapshot.inputs["job_description"] != updated
        assert snapshot.result == report["result"]


def test_public_application_uses_opening_snapshot(intake, fake_ai, fake_ollama):  # noqa: F811
    owner, job = intake
    opening = publish(owner, job, ["willing_to_relocate"]).json()["id"]
    assert submit(opening, document=make_pdf(SKILLS)).status_code == 204
    with Session(engine) as db, db.begin():
        db.scalar(select(Job)).description = {"title": "Changed"}
        candidate_id = db.scalar(select(Candidate.id))
    run_match(job, fake_ai, fake_ollama)
    url = f"/recruiter/candidates/{candidate_id}/match"
    path = url + "/" + client.get(url, headers=owner).json()["call_id"] + "/feedback"
    body = {"section": "overall", "assessment": "too_low", "expected_score": 100}
    assert client.put(path, headers=owner, json=body).status_code == 204
    with Session(engine) as db:
        assert (
            db.scalar(select(ReviewedMatch)).inputs["job_description"]
            == job["description"]
        )
