"""Export a local recruiter's corrections into private evaluation cases."""

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database import make_database_url
from app.models import Candidate, Job, Opening
from evaluations.legacy_matching import matching_input

PRIVATE = Path(__file__).with_name("private-feedback")


def local_engine(url):
    address = make_database_url(url)
    if address.host not in ("127.0.0.1", "::1") or address.query:
        raise ValueError(
            "Use a local database URL with a numeric loopback address and no connection overrides."
        )
    return create_engine(address, connect_args={"hostaddr": address.host})


def cases(db):
    for job in db.scalars(select(Job).where(Job.description_edited_at.is_not(None))):
        yield {
            "suite": "job_descriptions",
            "brief": job.brief,
            "reference": job.description,
        }
    for candidate in db.scalars(
        select(Candidate).where(
            Candidate.status.in_(("shortlisted", "rejected")),
            Candidate.profile_status == "done",
        )
    ):
        source = (
            db.get(Opening, candidate.opening_id)
            if candidate.opening_id
            else db.get(Job, candidate.job_id)
        )
        yield {
            "suite": "matching",
            "input": matching_input(source.description, candidate.profile),
            "recruiter_decision": candidate.status,
        }


def main():
    url = os.environ.get("EVAL_FEEDBACK_DATABASE_URL")
    if not url:
        raise SystemExit("Set EVAL_FEEDBACK_DATABASE_URL to your local database.")
    engine = local_engine(url)
    PRIVATE.mkdir(mode=0o700, exist_ok=True)
    with (
        Session(engine) as db,
        NamedTemporaryFile(mode="w", dir=PRIVATE, delete=False) as output,
    ):
        for case in cases(db):
            output.write(json.dumps(case) + "\n")
    Path(output.name).replace(PRIVATE / "feedback.jsonl")
    print("Saved private local feedback cases.")


if __name__ == "__main__":
    main()
