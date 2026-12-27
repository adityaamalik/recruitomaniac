import json
import uuid
from contextlib import nullcontext

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import cv_uploads
from app.database import engine
from app.models import Applicant, Candidate
from app.routes import applications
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


def test_public_application_stays_in_its_opening_list(store):
    owner = log_in("max@acme.de")
    job = ready_job(owner)
    opening = publish(owner, job, ["willing_to_relocate"]).json()["id"]
    assert submit(opening).status_code == 204
    assert (
        len(
            client.get(
                f"/recruiter/openings/{opening}/applications", headers=owner
            ).json()
        )
        == 1
    )
    assert (
        client.get(f"/recruiter/jobs/{job['id']}/candidates", headers=owner).json()
        == []
    )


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


def test_open_received_cv_after_closing_job(store, monkeypatch):
    owner = log_in("owner@acme.de")
    other = log_in("owner@other.de")
    opening = opening_for(owner)
    submission = uuid.uuid4()
    assert submit(opening, submission).status_code == 204
    client.post(f"/recruiter/openings/{opening}/close", headers=owner)
    listing = client.get(
        f"/recruiter/openings/{opening}/applications", headers=owner
    ).json()
    assert listing[0]["candidate_id"] == str(submission)
    assert listing[0]["original_filename"] == "example.pdf"
    assert "url" not in listing[0] and "storage_path" not in listing[0]

    signed_paths = []

    class Signer:
        def signed_cv_url(self, path):
            signed_paths.append(path)
            return "https://storage.example/temporary-link"

    monkeypatch.setattr(applications, "open_cv_storage", lambda: nullcontext(Signer()))
    url = f"/recruiter/candidates/{submission}/cv"
    assert client.get(url).status_code == 401
    denied = client.get(url, headers=other)
    missing = client.get(f"/recruiter/candidates/{uuid.uuid4()}/cv", headers=owner)
    assert denied.status_code == missing.status_code == 404
    assert denied.json() == missing.json()
    assert signed_paths == []

    response = client.get(url, headers=owner)
    assert response.status_code == 200
    assert response.json() == {"url": "https://storage.example/temporary-link"}
    assert "no-store" in response.headers["cache-control"]
    assert signed_paths == list(store.objects)


def test_cv_first_preview_then_submit_reviewed_details(store):
    from evaluations.pdf_fixture import make_pdf

    owner = log_in("owner@sample.example")
    opening = publish(owner, ready_job(owner), ["portfolio", "notice_period"]).json()[
        "id"
    ]
    document = make_pdf(b"""BT /F1 10 Tf 10 150 Td (Rowan Field) Tj
    0 -12 Td (Data Analyst | Glasgow, United Kingdom) Tj
    0 -12 Td (rowan.field@example.org) Tj
    0 -12 Td (Experience) Tj 0 -12 Td (2023 - present) Tj
    0 -12 Td (Portfolio: https://example.com/) Tj
    0 -12 Td (Notice period: 4 weeks) Tj
    0 -12 Td (Expected salary: GBP 45000 annually) Tj ET""")
    url = f"/openings/{opening}/application-preview"
    files = {"cv": ("rowan.pdf", document, "application/pdf")}
    preview = client.post(url, files=files)
    assert preview.status_code == 200 and preview.headers["cache-control"] == "no-store"
    suggestions = preview.json()
    assert suggestions == {
        "name": "Rowan Field",
        "email": "rowan.field@example.org",
        "city": "Glasgow",
        "country": "United Kingdom",
        "portfolio": "https://example.com/",
        "notice_period": "4 weeks",
    }
    assert store.objects == {}
    with Session(engine) as db:
        assert (
            db.scalar(select(Applicant)) is None
            and db.scalar(select(Candidate)) is None
        )
    assert (
        submit(opening, answers={"portfolio": "https://example.com/"}).status_code
        == 422
    )
    for answers in (
        {"notice_period": "2 weeks"},
        {"notice_period": "2 weeks", "portfolio": " "},
    ):
        assert (
            submit(
                opening, document=document, name="Rowan Field", answers=answers
            ).status_code
            == 204
        )
    received = client.get(
        f"/recruiter/openings/{opening}/applications", headers=owner
    ).json()
    assert all(row["answers"] == {"notice_period": "2 weeks"} for row in received)
    assert client.post(url, files={"cv": ("bad.pdf", b"invalid")}).status_code == 422
    assert (
        client.post(
            url, files={"cv": ("large.pdf", b"x" * (5 * 1024 * 1024 + 1))}
        ).status_code
        == 413
    )
    client.post(f"/recruiter/openings/{opening}/close", headers=owner)
    assert client.post(url, files=files).status_code == 404


def test_preview_limits_chunked_requests_and_preserves_manual_submission(
    store, monkeypatch
):
    from app import preview_limits

    owner = log_in("owner@sample.example")
    opening = publish(owner, ready_job(owner), ["portfolio"]).json()["id"]
    url = f"/openings/{opening}/application-preview"
    response = client.post(
        url,
        content=iter([b"--cv\r\n", b"a" * preview_limits.MAX_BODY]),
        headers={"Content-Type": "multipart/form-data; boundary=cv"},
    )
    assert response.status_code == 413
    monkeypatch.setattr(preview_limits, "PREVIEWS_PER_MINUTE", 1)
    assert client.post(url, files={"cv": ("test.pdf", b"")}).status_code == 429
    assert submit(opening, answers={}).status_code == 204
