from tests.helpers import client, log_in
from tests.test_jobs import edit_job, save_job


def ready_job(headers):
    job = save_job(headers).json()
    return client.patch(
        f"/recruiter/jobs/{job['id']}/status", headers=headers, json={"status": "ready"}
    ).json()


def publish(headers, job, questions=()):
    return client.post(
        f"/recruiter/jobs/{job['id']}/openings",
        headers=headers,
        json={"questions": list(questions)},
    )


def test_publish_is_explicit_and_company_scoped(empty_tables):
    owner = log_in("jane@acme.de")
    other = log_in("sam@other.de")
    draft = save_job(owner).json()
    job = ready_job(owner)
    assert client.get("/openings").json() == []
    assert publish(owner, draft).status_code == 409
    assert publish(other, job).status_code == 404
    assert publish(owner, job, ["unknown"]).status_code == 422
    response = publish(owner, job, ["notice_period"])
    assert response.status_code == 201
    url = f"/openings/{response.json()['id']}"
    assert edit_job(owner, job, title="Private edit").status_code == 200
    data = client.get(url).json()
    assert data["description"] == job["description"]
    assert data["questions"] == ["notice_period"]
    assert "brief" not in data and "created_by" not in data

    second = publish(other, ready_job(other)).json()
    assert {row["company"] for row in client.get("/openings").json()} == {
        "Acme",
        "Other",
    }
    assert client.post(f"/recruiter{url}/close", headers=other).status_code == 404
    assert client.post(f"/recruiter{url}/close", headers=owner).status_code == 204
    assert client.get(url).status_code == 404
    assert client.get("/openings").json() == [second]


def test_dashboard_publication_follows_openings(empty_tables):
    owner = log_in("owner@acme.de")
    job = ready_job(owner)

    def dashboard():
        return client.get("/recruiter/jobs", headers=owner).json()

    assert not dashboard()[0]["has_opening"]
    first = publish(owner, job).json()["id"]
    second = publish(owner, job).json()["id"]
    assert len(dashboard()) == 1
    assert dashboard()[0]["has_opening"]
    client.post(f"/recruiter/openings/{first}/close", headers=owner)
    assert dashboard()[0]["has_opening"]
    client.post(f"/recruiter/openings/{second}/close", headers=owner)
    assert not dashboard()[0]["has_opening"]
