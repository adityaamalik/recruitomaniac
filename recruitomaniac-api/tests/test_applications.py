import json
import uuid
from contextlib import nullcontext

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import cv_uploads
from app.database import engine
from app.models import Applicant, Candidate
from tests.helpers import client, log_in
from tests.test_candidate_uploads import FakeStorage, pdf
from tests.test_openings import publish, ready_job


@pytest.fixture
def store(monkeypatch, empty_tables):
    storage = FakeStorage()
    monkeypatch.setattr(cv_uploads, "open_cv_storage", lambda: nullcontext(storage))
    return storage


def submit(opening, submission=None, document=None, **changes):
    details = {
        "name": "Alex Example",
        "email": "Alex@example.org",
        "phone": "+49 123 456",
        "city": "Berlin",
        "country": "Germany",
        "answers": {"willing_to_relocate": "No"},
    } | changes
    return client.post(
        f"/openings/{opening}/applications",
        data={
            "submission_id": str(submission or uuid.uuid4()),
            "details": json.dumps(details),
        },
        files={
            "cv": (
                "example.pdf",
                pdf() if document is None else document,
                "application/pdf",
            )
        },
    )


def opening_for(headers):
    return publish(headers, ready_job(headers), ["willing_to_relocate"]).json()["id"]


def test_reuse_identity_across_companies_without_sharing_submissions(store):
    acme = log_in("owner@acme.de")
    other = log_in("owner@other.de")
    first = opening_for(acme)
    second = opening_for(other)
    submission = uuid.uuid4()
    assert submit(first, submission).status_code == 204
    assert submit(first, submission).status_code == 204
    assert submit(second, email="alex@example.org", city="Paris").status_code == 204
    assert len(store.objects) == 2
    with Session(engine) as db:
        assert len(db.scalars(select(Applicant)).all()) == 1
        assert len(db.scalars(select(Candidate)).all()) == 2
    url = f"/recruiter/openings/{first}/applications"
    assert client.get(url).status_code == 401
    assert client.get(url, headers=other).status_code == 404
    assert [row["city"] for row in client.get(url, headers=acme).json()] == ["Berlin"]


def test_invalid_or_closed_application_leaves_no_account_or_file(store):
    owner = log_in("max@acme.de")
    opening = opening_for(owner)
    for changes in (
        {"answers": {}},
        {"answers": {"willing_to_relocate": "sometimes"}},
        {"answers": {"willing_to_relocate": "Yes", "expected_salary": "42"}},
        {"city": " "},
        {"email": "invalid"},
        {"phone": "hello"},
        {"document": b"invalid"},
    ):
        assert submit(opening, **changes).status_code == 422
    client.post(f"/recruiter/openings/{opening}/close", headers=owner)
    assert submit(opening).status_code == 404
    assert store.objects == {}
    with Session(engine) as db:
        assert db.scalars(select(Applicant)).all() == []
