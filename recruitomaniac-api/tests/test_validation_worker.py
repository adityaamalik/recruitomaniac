import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app import (
    claim_worker,
    cv_storage,
    match_worker,
    profile_worker,
    retention,
    validation_worker,
)
from app.database import engine
from app.models import Candidate, CvLinkCheck
from tests.helpers import client, local_ollama, log_in, ollama_reply
from tests.test_applications import submit
from tests.test_candidate_profile import PROFILE
from tests.test_cv_links import linked_pdf
from tests.test_openings import publish
from tests.test_profile_worker import intake, recruiter_upload  # noqa: F401


@pytest.mark.parametrize("public", [False, True])
def test_match_queues_private_report_for_both_intakes(
    intake,  # noqa: F811
    public,
    fake_ai,
    fake_ollama,
    monkeypatch,
):
    owner, job = intake
    if public:
        opening = publish(owner, job, ["willing_to_relocate"]).json()["id"]
        candidate = uuid.uuid4()
        assert (
            submit(opening, submission=candidate, document=linked_pdf()).status_code
            == 204
        )
    else:
        candidate = recruiter_upload(intake, linked_pdf())

    base = f"/recruiter/candidates/{candidate}"
    url = base + "/link-validation"
    assert client.get(url, headers=owner).json()["status"] == "waiting_for_match"
    assert client.post(url + "/retry", headers=owner).status_code == 409
    assert not validation_worker.process_one()
    assert not claim_worker.process_one(fake_ai)
    from tests.helpers import missing_match

    findings = missing_match(job["description"])
    fake_ollama(
        local_ollama(ollama_reply(PROFILE | {"skills": []}), ollama_reply(findings))
    )
    assert profile_worker.process_one(fake_ai)
    assert not validation_worker.process_one()
    assert match_worker.process_one(fake_ai)
    before = client.get(base + "/match", headers=owner).json()
    assert before["status"] == "done"
    assert client.get(url, headers=owner).json()["status"] == "pending"

    def check(url):
        return (
            {"status": "working", "detail": "HTTP 200"}
            if "github.com" in url
            else {"status": "broken", "detail": "HTTP 404"}
        )

    monkeypatch.setattr(validation_worker, "check_link", check)
    # Simulate a later refresh failing while the original report is still queued.
    with Session(engine) as db, db.begin():
        db.get(Candidate, candidate).match_status = "failed"
    before["status"] = "failed"
    assert validation_worker.process_one()
    assert not validation_worker.process_one()
    foreign = log_in("outsider@other.example")
    assert client.get(url).status_code == 401
    assert client.get(url, headers=foreign).status_code == 404
    assert client.post(url + "/retry", headers=foreign).status_code == 404
    response = client.get(url, headers=owner)
    assert response.headers["cache-control"] == "private, no-store"
    report = response.json()
    assert report["status"] == "done" and report["checked_at"]
    assert [(r["status"], r["pages"]) for r in report["links"]] == [
        ("working", [1, 2]),
        ("broken", [2]),
    ]
    assert client.get(base + "/match", headers=owner).json() == before

    retry = base + "/claim-validation/retry"
    assert client.post(retry, headers=foreign).status_code == 404
    assert report["research"]["status"] == "pending"
    from app.validation_web import ResearchTools

    def inspect(tools, tool, target):
        assert tool == "read" and target == 0
        live = client.get(url, headers=owner).json()["research"]
        assert live["stage"] == "read" and live["actions"] == ["read"]
        assert live["searches"] == 0 and live["search_limit"] == 10
        assert client.post(retry, headers=owner).status_code == 204
        assert not claim_worker.process_one(fake_ai)
        return {
            "text": "Alex Example project portfolio",
            "url": "https://github.com/example",
        }

    monkeypatch.setattr(ResearchTools, "visit", inspect)
    fake_ollama(
        local_ollama(
            ollama_reply(
                {"priorities": ["Project portfolio", "Invented"], "targets": [0, 0, 99]}
            ),
            ollama_reply({"tool": "finish", "target": 0, "query": ""}),
            ollama_reply(
                {
                    "summary": "Portfolio available.",
                    "findings": [
                        {
                            "claim": "Project portfolio",
                            "status": "supported",
                            "reason": "The site identifies the author.",
                            "citations": [
                                {
                                    "observation": 0,
                                    "quote": "project portfolio",
                                    "identity_quote": "Alex Example",
                                }
                            ],
                            "question": "",
                        }
                    ],
                }
            ),
        )
    )
    assert claim_worker.process_one(fake_ai)
    done = client.get(url, headers=owner).json()["research"]
    assert done["status"] == "done"
    assert done["plan"] == ["Project portfolio"]
    assert done["actions"] == ["read"]
    assert done["events"][0]["domain"] == "github.com"
    assert (
        done["report"]["findings"][0]["citations"][0]["url"]
        == "https://github.com/example"
    )
    assert not claim_worker.process_one(fake_ai)
    assert client.get(base + "/match", headers=owner).json() == before

    assert client.post(retry, headers=owner).status_code == 204
    from app.ai.client import AiBudgetExceeded

    def over_budget(*args):
        raise AiBudgetExceeded("private")

    monkeypatch.setattr(claim_worker, "investigate", over_budget)
    assert claim_worker.process_one(fake_ai)
    failed = client.get(url, headers=owner).json()
    assert failed["status"] == "done" and failed["research"]["status"] == "failed"
    assert "private" not in failed["research"]["error"]

    # A legacy matched CV can also be explicitly queued without a backfill.
    with Session(engine) as db, db.begin():
        db.delete(db.get(CvLinkCheck, candidate))
    assert client.get(url, headers=owner).json()["status"] == "not_run"
    for _ in range(2):
        assert client.post(url + "/retry", headers=owner).status_code == 204
    assert validation_worker.process_one()
    monkeypatch.setattr(retention, "open_cv_storage", cv_storage.open_cv_storage)
    assert client.delete(base, headers=owner).status_code == 204
    with Session(engine) as db:
        assert db.get(CvLinkCheck, candidate) is None


def test_batches_resume_without_repeating_completed_checks(monkeypatch):
    seen = []

    def check(url):
        seen.append(url)
        return {"status": "working"}

    monkeypatch.setattr(validation_worker, "check_link", check)
    links = [{"url": str(i), "status": "pending"} for i in range(5)]
    first = validation_worker.check_batch({"links": links})
    assert sum(link["status"] == "pending" for link in first["links"]) == 2
    second = validation_worker.check_batch(first)
    assert all(link["status"] == "working" for link in second["links"])
    assert seen == [str(i) for i in range(5)]


def expire_lease(candidate):
    with Session(engine) as db, db.begin():
        db.get(CvLinkCheck, candidate).claim_until = datetime.now(UTC) - timedelta(
            seconds=1
        )


def test_transient_failures_back_off_and_stop_after_three_tries(intake, monkeypatch):  # noqa: F811
    candidate = recruiter_upload(intake, linked_pdf())
    with Session(engine) as db, db.begin():
        db.add(CvLinkCheck(candidate_id=candidate))

    def unavailable(state):
        raise HTTPException(503, "Storage temporarily unavailable")

    monkeypatch.setattr(validation_worker.validation_agent, "invoke", unavailable)
    for attempt in range(1, 4):
        assert validation_worker.process_one()
        assert not validation_worker.process_one()
        with Session(engine) as db:
            report = db.get(CvLinkCheck, candidate)
            assert report.attempts == attempt
            assert report.status == ("failed" if attempt == 3 else "pending")
        if attempt < 3:
            expire_lease(candidate)


def test_late_write_after_reclaim_cannot_replace_new_report(intake, monkeypatch):  # noqa: F811
    candidate = recruiter_upload(intake, linked_pdf())
    with Session(engine) as db, db.begin():
        db.add(CvLinkCheck(candidate_id=candidate))

    def finish_late(state):
        expire_lease(candidate)
        monkeypatch.setattr(
            validation_worker.validation_agent, "invoke", lambda state: {"links": []}
        )
        assert validation_worker.process_one()
        return {"links": [{"status": "pending"}]}

    monkeypatch.setattr(validation_worker.validation_agent, "invoke", finish_late)
    assert validation_worker.process_one()
    with Session(engine) as db:
        report = db.get(CvLinkCheck, candidate)
        assert (report.status, report.links, report.attempts) == ("done", [], 0)
