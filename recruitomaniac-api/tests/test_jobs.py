"""Tests for saving and listing jobs (app/routes/recruiter.py).

Most of them need the test database (see conftest.py).
"""

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import engine
from app.models import AiCall, Job
from tests.helpers import client, gemini_error, gemini_reply, log_in
from tests.test_job_description import BRIEF, GOOD_ANSWER


def save_job(headers, title="Senior React Developer", ai_call_id=None):
    body = {
        "brief": BRIEF,
        "description": GOOD_ANSWER | {"title": title},
        "ai_call_id": ai_call_id,
    }
    return client.post("/recruiter/jobs", json=body, headers=headers)


def generate(headers):
    """Generate a job description with the fake Gemini and return its ai_call_id."""
    response = client.post(
        "/recruiter/job-descriptions/generate", json={"brief": BRIEF}, headers=headers
    )
    return response.json()["ai_call_id"]


def ai_call_of(job_id) -> uuid.UUID | None:
    """Which AI call the saved job is linked to, read from the database."""
    with Session(engine) as session:
        return session.get(Job, uuid.UUID(job_id)).ai_call_id


@pytest.mark.parametrize(
    "method, path",
    [
        ("POST", "/recruiter/jobs"),
        ("GET", "/recruiter/jobs"),
        ("GET", f"/recruiter/jobs/{uuid.uuid4()}"),
        ("PATCH", f"/recruiter/jobs/{uuid.uuid4()}"),
        ("PATCH", f"/recruiter/jobs/{uuid.uuid4()}/status"),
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
    assert set(jobs[0]) == {
        "id",
        "title",
        "status",
        "created_by",
        "created_at",
        "has_opening",
    }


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


# Linking a saved job to the AI call that wrote it


def test_saved_job_is_linked_to_the_ai_call(empty_tables, fake_gemini):
    fake_gemini(lambda request: gemini_reply(GOOD_ANSWER))
    jane = log_in("jane@acme.de")
    ai_call_id = generate(jane)

    response = save_job(jane, ai_call_id=ai_call_id)

    assert response.status_code == 201
    assert str(ai_call_of(response.json()["id"])) == ai_call_id


def test_job_can_be_saved_without_an_ai_call(empty_tables):
    response = save_job(log_in("jane@acme.de"))

    assert response.status_code == 201
    assert ai_call_of(response.json()["id"]) is None


def test_colleague_can_save_a_job_generated_by_someone_else(empty_tables, fake_gemini):
    fake_gemini(lambda request: gemini_reply(GOOD_ANSWER))
    ai_call_id = generate(log_in("jane@acme.de"))

    response = save_job(log_in("max@acme.de"), ai_call_id=ai_call_id)

    assert response.status_code == 201


def test_cannot_link_another_companys_ai_call(empty_tables, fake_gemini):
    fake_gemini(lambda request: gemini_reply(GOOD_ANSWER))
    ai_call_id = generate(log_in("jane@acme.de"))

    response = save_job(log_in("john@other.de"), ai_call_id=ai_call_id)

    assert response.status_code == 422
    assert response.json() == {"detail": "Unknown AI call."}


def test_cannot_link_a_failed_ai_call(empty_tables, fake_gemini):
    # The first attempt fails, the retry works: link only the attempt that worked.
    replies = [gemini_error(503, "UNAVAILABLE"), gemini_reply(GOOD_ANSWER)]
    fake_gemini(lambda request: replies.pop(0))
    jane = log_in("jane@acme.de")
    worked = generate(jane)
    with Session(engine) as session:
        failed = session.scalars(select(AiCall.id).where(~AiCall.succeeded)).one()

    assert save_job(jane, ai_call_id=str(failed)).status_code == 422
    assert save_job(jane, ai_call_id=worked).status_code == 201


def test_cannot_link_an_ai_call_that_does_not_exist(empty_tables):
    response = save_job(log_in("jane@acme.de"), ai_call_id=str(uuid.uuid4()))

    assert response.status_code == 422


# Editing (PATCH /recruiter/jobs/{id})


def edit_job(headers, job, **changes):
    """Send the job's description with some fields changed, like the edit form."""
    body = {
        "description": job["description"] | changes,
        "updated_at": job["updated_at"],
    }
    return client.patch(f"/recruiter/jobs/{job['id']}", json=body, headers=headers)


def test_edit_a_job(empty_tables):
    jane = log_in("jane@acme.de")
    job = save_job(jane).json()

    response = edit_job(jane, job, title="Lead React Developer", nice_to_have=[])

    assert response.status_code == 200
    edited = response.json()
    assert edited["title"] == "Lead React Developer"
    assert edited["description"]["nice_to_have"] == []
    assert edited["updated_at"] > job["updated_at"]
    # The change is saved: loading the job again shows it.
    reloaded = client.get(f"/recruiter/jobs/{job['id']}", headers=jane).json()
    assert reloaded == edited


def test_changed_estimates_lose_their_ai_estimate_mark(empty_tables):
    jane = log_in("jane@acme.de")
    job = save_job(jane).json()  # work_mode and employment_type are estimates

    edited = edit_job(jane, job, work_mode="remote").json()

    assert edited["description"]["estimated_fields"] == ["employment_type"]


def test_recruiter_can_confirm_an_estimate_without_changing_it(empty_tables):
    jane = log_in("jane@acme.de")
    job = save_job(jane).json()

    edited = edit_job(jane, job, estimated_fields=["work_mode"]).json()

    assert edited["description"]["estimated_fields"] == ["work_mode"]


def test_editing_cannot_mark_new_estimates(empty_tables):
    jane = log_in("jane@acme.de")
    job = save_job(jane).json()

    edited = edit_job(jane, job, estimated_fields=["salary", "work_mode"]).json()

    assert edited["description"]["estimated_fields"] == ["work_mode"]


def test_saving_over_a_colleagues_edit_is_refused(empty_tables):
    jane = log_in("jane@acme.de")
    john = log_in("john@acme.de")
    job = save_job(jane).json()

    # Both opened the same version. John saves first.
    assert edit_job(john, job, title="John's title").status_code == 200
    response = edit_job(jane, job, title="Jane's title")

    assert response.status_code == 409
    reloaded = client.get(f"/recruiter/jobs/{job['id']}", headers=jane).json()
    assert reloaded["title"] == "John's title"


def test_editing_twice_in_a_row_works(empty_tables):
    jane = log_in("jane@acme.de")
    job = save_job(jane).json()

    first = edit_job(jane, job, title="First edit").json()
    response = edit_job(jane, first, title="Second edit")

    assert response.status_code == 200
    assert response.json()["title"] == "Second edit"


def test_edit_in_the_wrong_format_is_refused(empty_tables):
    jane = log_in("jane@acme.de")
    job = save_job(jane).json()

    response = edit_job(jane, job, salary={"minimum": "a lot"})

    assert response.status_code == 422


def test_other_companies_cannot_edit_the_job(empty_tables):
    jane = log_in("jane@acme.de")
    hank = log_in("hank@globex.com")
    job = save_job(jane).json()

    assert edit_job(hank, job, title="Hacked").status_code == 404
    status = client.patch(
        f"/recruiter/jobs/{job['id']}/status", json={"status": "ready"}, headers=hank
    )
    assert status.status_code == 404


# Status (PATCH /recruiter/jobs/{id}/status)


def test_mark_a_job_ready_and_back_to_draft(empty_tables):
    jane = log_in("jane@acme.de")
    job = save_job(jane).json()
    url = f"/recruiter/jobs/{job['id']}/status"

    ready = client.patch(url, json={"status": "ready"}, headers=jane)
    assert ready.status_code == 200
    assert ready.json()["status"] == "ready"
    assert client.get("/recruiter/jobs", headers=jane).json()[0]["status"] == "ready"

    draft = client.patch(url, json={"status": "draft"}, headers=jane)
    assert draft.json()["status"] == "draft"


def test_unknown_status_is_refused(empty_tables):
    jane = log_in("jane@acme.de")
    job = save_job(jane).json()

    response = client.patch(
        f"/recruiter/jobs/{job['id']}/status",
        json={"status": "published"},
        headers=jane,
    )

    assert response.status_code == 422
