import uuid
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import retention
from app.database import engine
from app.models import Applicant, Candidate
from tests.helpers import client, log_in
from tests.test_applications import store, submit  # noqa: F401
from tests.test_openings import publish, ready_job


def test_sweep_manual_erasure_and_shared_identity(store, monkeypatch):  # noqa: F811
    monkeypatch.setattr(retention, "open_cv_storage", lambda: nullcontext(store))
    owner = log_in("owner@acme.de")
    foreign = log_in("owner@other.de")
    opening = publish(owner, ready_job(owner), ["willing_to_relocate"]).json()["id"]
    other_opening = publish(
        foreign, ready_job(foreign), ["willing_to_relocate"]
    ).json()["id"]
    ids = [uuid.uuid4() for _ in range(3)]
    for i, id_ in enumerate(ids):
        assert (
            submit(other_opening if i == 2 else opening, submission=id_).status_code
            == 204
        )
    now = datetime.now(UTC)
    with Session(engine) as db, db.begin():
        for id_, days in zip(ids, [181, 179, 0], strict=True):
            candidate = db.get(Candidate, id_)
            if days:
                candidate.status = "rejected"
                candidate.rejected_at = now - timedelta(days=days)
    url = f"/recruiter/candidates/{ids[1]}"
    assert client.get(url, headers=owner).json()["delete_after"] is not None
    assert retention.sweep(apply=False, now=now) == (1, 0) and len(store.objects) == 3
    assert retention.sweep(apply=True, now=now) == (1, 0) and len(store.objects) == 2
    assert retention.sweep(apply=True, now=now) == (0, 0)
    assert client.delete(url, headers=foreign).status_code == 404

    def fail(_):
        raise httpx.ReadTimeout("temporary")

    with monkeypatch.context() as m:
        m.setattr(store, "remove", fail)
        assert client.delete(url, headers=owner).status_code == 503
    assert client.get(url, headers=owner).status_code == 200
    assert client.delete(url, headers=owner).status_code == 204
    with Session(engine) as db:
        assert db.scalar(select(Applicant.id)) is not None
    assert (
        client.delete(f"/recruiter/candidates/{ids[2]}", headers=foreign).status_code
        == 204
    )
    with Session(engine) as db:
        assert db.scalar(select(Applicant.id)) is None
        assert db.scalar(select(Candidate.id)) is None
    assert not store.objects
