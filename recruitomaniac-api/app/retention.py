"""Remove rejected candidates past their retention date, one transaction at a time."""

import argparse
import logging
from datetime import UTC, datetime, timedelta

import httpx
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.cv_storage import open_cv_storage
from app.database import engine
from app.models import Applicant, Candidate

logger = logging.getLogger(__name__)


def deletion_date(rejected_at: datetime | None) -> datetime | None:
    if rejected_at:
        return rejected_at.astimezone(UTC) + timedelta(
            days=settings.candidate_retention_days
        )
    return None


def erase(db: Session, candidate: Candidate) -> None:
    """Caller owns the candidate row lock. Keep the path on any Storage error."""
    applicant = None
    if candidate.applicant_id:
        # Application intake also locks this identity before creating a submission.
        applicant = db.get(Applicant, candidate.applicant_id, with_for_update=True)
    try:
        with open_cv_storage() as storage:
            storage.remove([candidate.storage_path])
    except httpx.HTTPError:
        raise HTTPException(503, "Could not remove the PDF. Please retry.") from None
    db.delete(candidate)
    db.flush()
    if applicant and not db.scalar(
        select(Candidate.id).where(Candidate.applicant_id == applicant.id).limit(1)
    ):
        db.delete(applicant)


def sweep(*, apply: bool, now: datetime | None = None) -> tuple[int, int]:
    cutoff = (now or datetime.now(UTC)) - timedelta(
        days=settings.candidate_retention_days
    )
    eligible = (Candidate.status == "rejected", Candidate.rejected_at <= cutoff)
    with Session(engine) as db:
        ids = db.scalars(select(Candidate.id).where(*eligible)).all()
    if not apply:
        return len(ids), 0
    removed = failed = 0
    for candidate_id in ids:
        with Session(engine) as db, db.begin():
            # A recruiter may have reopened a candidate after the initial scan.
            candidate = db.scalar(
                select(Candidate)
                .where(Candidate.id == candidate_id, *eligible)
                .with_for_update(skip_locked=True)
            )
            if candidate is None:
                continue
            try:
                erase(db, candidate)
            except HTTPException:
                failed += 1
                continue
            removed += 1
    return removed, failed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply", action="store_true", help="Delete eligible rows and PDFs."
    )
    options = parser.parse_args()
    count, failed = sweep(apply=options.apply)
    print(f"{'Removed' if options.apply else 'Eligible'}: {count}. Failed: {failed}.")
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
