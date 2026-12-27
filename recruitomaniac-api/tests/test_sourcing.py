import uuid

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.database import engine
from app.models import Candidate, SourcingReport
from tests.helpers import log_in
from tests.test_openings import publish, ready_job


def test_prospect_storage_is_private_and_separate_from_applications(empty_tables):
    owner = log_in("owner@studio.example")
    opening = uuid.UUID(publish(owner, ready_job(owner)).json()["id"])
    with Session(engine) as db, db.begin():
        db.add(SourcingReport(opening_id=opening))
        db.flush()
        assert db.get(SourcingReport, opening).prospects == []
        assert db.scalar(select(Candidate)) is None
        assert db.scalar(
            text(
                "select relrowsecurity from pg_class where oid = 'sourcing_reports'::regclass"
            )
        )
