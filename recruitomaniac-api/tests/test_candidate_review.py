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


def test_rank_zero_before_unscored_and_filter_stale_matches(store):  # noqa: F811
    import uuid

    from sqlalchemy.orm import Session

    from app.database import engine
    from app.match_worker import match_inputs
    from app.models import AiCall, Candidate
    from tests.test_candidate_profile import PROFILE
    from tests.test_candidate_uploads import pdf, upload

    owner = log_in("reviewer@acme.de")
    job = ready_job(owner)
    path = f"/recruiter/jobs/{job['id']}/candidates"
    records = upload((path, owner), pdf(), pdf(), pdf(), pdf()).json()
    with Session(engine) as db, db.begin():
        for record, score in zip(records[:3], [0, 100, 80], strict=True):
            row = db.get(Candidate, uuid.UUID(record["id"]))
            call = AiCall(
                company_id=row.company_id,
                feature="candidate_profile",
                provider="ollama",
                model="test",
                prompt_version="v1",
                attempt=1,
                succeeded=True,
                duration_ms=1,
            )
            db.add(call)
            db.flush()
            row.profile_status, row.profile_call_id, row.profile = (
                "done",
                call.id,
                PROFILE,
            )
            row.match_status, row.match_result = "done", {"score": score}
            if score != 100:
                row.match_result["findings"] = [{"supported": False}]
            _, row.match_key = match_inputs(db, row)
            if score == 80:
                row.match_key = "older-version"
    result = client.get(path + "?view=review", headers=owner).json()
    assert [item["score"] for item in result] == [100, 0, None, None]
    assert [(r["supported_count"], r["requirement_count"]) for r in result] == [
        (None, None),
        (0, 1),
        (None, None),
        (None, None),
    ]
    assert (
        next(item for item in result if item["id"] == records[2]["id"])["match_status"]
        == "stale"
    )
