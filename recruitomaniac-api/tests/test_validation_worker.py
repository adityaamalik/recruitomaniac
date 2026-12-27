import uuid

import pytest
from sqlalchemy.orm import Session

from app import cv_storage, match_worker, profile_worker, retention, validation_worker
from app.database import engine
from app.models import CvLinkCheck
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
    findings = [
        {"requirement_index": i, "supported": False, "evidence": []}
        for i in range(len(job["description"]["requirements"]))
    ]
    fake_ollama(
        local_ollama(
            ollama_reply(PROFILE | {"skills": []}), ollama_reply({"findings": findings})
        )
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
