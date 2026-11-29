"""Tests for saving and listing jobs (app/routes/recruiter.py).

Most of them need the test database (see conftest.py).
"""

import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.test_job_description import BRIEF, GOOD_ANSWER

client = TestClient(app)


def log_in(email):
    """Log in through the API, like the web app does, and return the headers."""
    response = client.post("/auth/login", json={"email": email, "code": "0000"})
    return {"Authorization": f"Bearer {response.json()['token']}"}


def save_job(headers, title="Senior React Developer"):
    body = {"brief": BRIEF, "description": GOOD_ANSWER | {"title": title}}
    return client.post("/recruiter/jobs", json=body, headers=headers)


@pytest.mark.parametrize(
    "method, path",
    [
        ("POST", "/recruiter/jobs"),
        ("GET", "/recruiter/jobs"),
        ("GET", f"/recruiter/jobs/{uuid.uuid4()}"),
    ],
)
def test_jobs_need_a_login(method, path):
    response = client.request(method, path)

    assert response.status_code == 401


def test_save_a_job(empty_tables):
    jane = log_in("jane@acme.de")

    response = save_job(jane)

    assert response.status_code == 201
    job = response.json()
    assert job["title"] == "Senior React Developer"
    assert job["status"] == "draft"
    assert job["created_by"] == "jane@acme.de"
    assert job["brief"] == BRIEF
    assert job["description"] == GOOD_ANSWER


def test_get_a_saved_job(empty_tables):
    jane = log_in("jane@acme.de")
    saved = save_job(jane).json()

    response = client.get(f"/recruiter/jobs/{saved['id']}", headers=jane)

    assert response.status_code == 200
    assert response.json() == saved


def test_list_shows_the_company_jobs_newest_first(empty_tables):
    jane = log_in("jane@acme.de")
    save_job(jane, title="First job")
    save_job(jane, title="Second job")

    response = client.get("/recruiter/jobs", headers=jane)

    assert response.status_code == 200
    jobs = response.json()
    assert [job["title"] for job in jobs] == ["Second job", "First job"]
    # The list is short: no brief or description in it.
    assert set(jobs[0]) == {"id", "title", "status", "created_by", "created_at"}


def test_list_starts_empty(empty_tables):
    response = client.get("/recruiter/jobs", headers=log_in("jane@acme.de"))

    assert response.json() == []


def test_colleagues_see_each_others_jobs(empty_tables):
    jane = log_in("jane@acme.de")
    john = log_in("john@acme.de")
    job_id = save_job(jane).json()["id"]

    assert [
        job["id"] for job in client.get("/recruiter/jobs", headers=john).json()
    ] == [job_id]
    assert client.get(f"/recruiter/jobs/{job_id}", headers=john).status_code == 200


def test_other_companies_cannot_see_the_jobs(empty_tables):
    jane = log_in("jane@acme.de")
    hank = log_in("hank@globex.com")
    job_id = save_job(jane).json()["id"]

    assert client.get("/recruiter/jobs", headers=hank).json() == []

    response = client.get(f"/recruiter/jobs/{job_id}", headers=hank)
    assert response.status_code == 404
    assert response.json() == {"detail": "Job not found."}


def test_unknown_job_returns_404(empty_tables):
    response = client.get(
        f"/recruiter/jobs/{uuid.uuid4()}", headers=log_in("jane@acme.de")
    )

    assert response.status_code == 404


def test_job_id_that_is_not_an_id_returns_422(empty_tables):
    response = client.get("/recruiter/jobs/hello", headers=log_in("jane@acme.de"))

    assert response.status_code == 422


def test_job_description_in_the_wrong_format_is_refused(empty_tables):
    jane = log_in("jane@acme.de")
    broken = GOOD_ANSWER | {"work_mode": "sometimes"}

    response = client.post(
        "/recruiter/jobs", json={"brief": BRIEF, "description": broken}, headers=jane
    )

    assert response.status_code == 422


def test_brief_that_is_too_short_is_refused(empty_tables):
    jane = log_in("jane@acme.de")

    response = client.post(
        "/recruiter/jobs",
        json={"brief": "short", "description": GOOD_ANSWER},
        headers=jane,
    )

    assert response.status_code == 422


def test_deleted_user_cannot_save_jobs(migrated_database, auth_header):
    # auth_header is a real token for a user who isn't in the database.
    response = save_job(auth_header)

    assert response.status_code == 401
