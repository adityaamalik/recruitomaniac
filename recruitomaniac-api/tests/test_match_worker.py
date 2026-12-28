import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import match_worker, profile_worker
from app.database import engine
from app.models import Candidate, Job
from tests.helpers import client, gemini_reply, local_ollama, log_in, ollama_reply
from tests.test_applications import submit
from tests.test_candidate_profile import PROFILE
from tests.test_cv_text import SKILLS, make_pdf
from tests.test_openings import publish
from tests.test_profile_worker import intake, recruiter_upload  # noqa: F401


def test_match_sources_reuse_stale_retries_and_ownership(
    intake,  # noqa: F811
    fake_ai,
    fake_ollama,
    fake_gemini,
    monkeypatch,
):
    owner, job = intake
    uploaded = recruiter_upload(intake, make_pdf(SKILLS))
    with Session(engine) as db, db.begin():
        saved = db.get(Job, uuid.UUID(job["id"]))
        saved.description = saved.description | {"requirements": ["SQL"]}
    opening = publish(owner, job, ["willing_to_relocate"]).json()["id"]
    assert (
        submit(opening, submission=uuid.uuid4(), document=make_pdf(SKILLS)).status_code
        == 204
    )
    assert not match_worker.process_one(fake_ai)
    fake_ollama(local_ollama(ollama_reply(PROFILE), ollama_reply(PROFILE)))
    for _ in range(2):
        assert profile_worker.process_one(fake_ai)
    from app.config import settings

    monkeypatch.setattr(settings, "ai_environment", "hosted")
    from tests.helpers import missing_match

    answer = missing_match(job["description"] | {"requirements": ["SQL"]})
    answer["score"] = 100
    answer["findings"][0].update(
        status="matched", reason="SQL is listed.", evidence=["SQL"]
    )
    replies = iter(
        [answer, answer, answer | {"findings": []}, answer | {"findings": []}]
    )
    sent = fake_gemini(lambda _: gemini_reply(next(replies)))
    for _ in range(2):
        assert match_worker.process_one(fake_ai)
    with Session(engine) as db:
        public = db.scalar(
            select(Candidate.id).where(Candidate.opening_id.is_not(None))
        )
        assert all(r.status == "new" for r in db.scalars(select(Candidate)))
    url = f"/recruiter/candidates/{uploaded}/match"
    assert client.get(url, headers=owner).json()["result"]["score"] == 100
    other = log_in("owner@other.de")
    assert client.get(url, headers=other).status_code == 404
    assert client.post(url + "/retry", headers=other).status_code == 404
    assert client.post(url + "/retry", headers=owner).json()["status"] == "done"
    assert not match_worker.process_one(fake_ai)
    with Session(engine) as db, db.begin():
        saved = db.get(Job, uuid.UUID(job["id"]))
        saved.description = saved.description | {"requirements": ["Rust"]}
    assert client.get(url, headers=owner).json()["stale"]
    assert not client.get(
        f"/recruiter/candidates/{public}/match", headers=owner
    ).json()["stale"]
    assert client.post(url + "/retry", headers=owner).json()["status"] == "pending"
    assert match_worker.process_one(fake_ai)
    # An incomplete assessment and failed repair preserve the last valid score.
    assert client.get(url, headers=owner).json()["status"] == "failed"
    assert client.get(url, headers=owner).json()["result"]["score"] == 100
    assert len(sent) == 4
