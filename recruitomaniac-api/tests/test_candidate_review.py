from tests.helpers import client, log_in
from tests.test_applications import store, submit  # noqa: F401
from tests.test_openings import publish, ready_job


def test_recruiter_decision_timestamps_filter_and_tenant_boundary(store):  # noqa: F811
    owner = log_in("owner@acme.de")
    foreign = log_in("owner@elsewhere.de")
    job = ready_job(owner)
    opening = publish(owner, job, ["willing_to_relocate"]).json()["id"]
    assert submit(opening).status_code == 204
    url = f"/recruiter/jobs/{job['id']}/candidates?view=review"
    (candidate,) = client.get(url, headers=owner).json()
    assert candidate["name"] and candidate["profile_status"] == "pending"
    details = f"/recruiter/candidates/{candidate['id']}"
    assert client.get(details, headers=foreign).status_code == 404
    assert (
        client.patch(
            details + "/status", headers=foreign, json={"status": "rejected"}
        ).status_code
        == 404
    )
    for status in ("rejected", "rejected", "shortlisted"):
        response = client.patch(
            details + "/status", headers=owner, json={"status": status}
        )
        assert response.status_code == 200
        data = response.json()
        assert bool(data["rejected_at"]) == (status == "rejected")
        if candidate["status"] == status:
            assert candidate["rejected_at"] == data["rejected_at"]
        candidate = data
    assert client.get(url + "&status=rejected", headers=owner).json() == []
    assert client.get(url + "&status=shortlisted", headers=owner).json() == [candidate]
    assert (
        client.patch(
            details + "/status", headers=owner, json={"status": "hired"}
        ).status_code
        == 422
    )
