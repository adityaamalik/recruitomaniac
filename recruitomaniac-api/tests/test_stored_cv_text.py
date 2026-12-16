import uuid
from contextlib import nullcontext

import pytest

from app import cv_uploads
from app.routes import applications
from tests.helpers import client, log_in
from tests.test_applications import submit
from tests.test_candidate_uploads import FakeStorage, upload
from tests.test_cv_text import IMAGE_ONLY, NAME, SKILLS, make_pdf
from tests.test_openings import publish, ready_job


@pytest.fixture
def storage(monkeypatch, empty_tables):
    store = FakeStorage()

    def open_store():
        return nullcontext(store)

    monkeypatch.setattr(cv_uploads, "open_cv_storage", open_store)
    monkeypatch.setattr(applications, "open_cv_storage", open_store)
    return store


def test_read_text_from_both_intake_paths(storage):
    owner = log_in("owner@acme.de")
    colleague = log_in("colleague@acme.de")
    job = ready_job(owner)
    opening = publish(owner, job, ["willing_to_relocate"]).json()["id"]

    uploaded = upload(
        (f"/recruiter/jobs/{job['id']}/candidates", owner),
        make_pdf(NAME, IMAGE_ONLY, SKILLS),
    )
    assert uploaded.status_code == 201
    applicant_id = uuid.uuid4()
    assert (
        submit(opening, submission=applicant_id, document=make_pdf(SKILLS)).status_code
        == 204
    )

    for candidate_id, expected in [
        (uploaded.json()[0]["id"], ["René Example", "", "Skills\nPython and SQL"]),
        (applicant_id, ["Skills\nPython and SQL"]),
    ]:
        response = client.get(
            f"/recruiter/candidates/{candidate_id}/cv/text", headers=colleague
        )
        assert response.status_code == 200
        assert response.json() == {"pages": expected}
        assert response.headers["cache-control"] == "private, no-store"


def test_access_is_checked_before_opening_storage(storage, monkeypatch):
    owner = log_in("owner@acme.de")
    job = ready_job(owner)
    result = upload((f"/recruiter/jobs/{job['id']}/candidates", owner), make_pdf(NAME))
    url = f"/recruiter/candidates/{result.json()[0]['id']}/cv/text"
    monkeypatch.setattr(
        applications,
        "open_cv_storage",
        lambda: pytest.fail("unexpected storage access"),
    )
    assert client.get(url).status_code == 401
    foreign = client.get(url, headers=log_in("other@elsewhere.de"))
    missing = client.get(f"/recruiter/candidates/{uuid.uuid4()}/cv/text", headers=owner)
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()


def test_image_only_application_is_accepted_but_has_no_text(storage):
    owner = log_in("owner@acme.de")
    opening = publish(owner, ready_job(owner), ["willing_to_relocate"]).json()["id"]
    candidate_id = uuid.uuid4()
    assert (
        submit(
            opening, submission=candidate_id, document=make_pdf(IMAGE_ONLY)
        ).status_code
        == 204
    )
    response = client.get(
        f"/recruiter/candidates/{candidate_id}/cv/text", headers=owner
    )
    assert response.status_code == 422
    assert response.json() == {"detail": "The PDF contains no readable text."}
    assert len(storage.objects) == 1
