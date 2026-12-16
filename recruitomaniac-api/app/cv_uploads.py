"""Validate recruiter uploads and keep candidate rows and stored PDFs together."""

import logging
import uuid
from datetime import datetime

import httpx
from fastapi import HTTPException, UploadFile
from pydantic import BaseModel
from pypdf import PdfReader
from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.cv_storage import MAX_PDF_BYTES, open_cv_storage
from app.models import Candidate, User

logger = logging.getLogger(__name__)


class UploadedCandidate(BaseModel):
    id: uuid.UUID
    original_filename: str
    status: str
    created_at: datetime


def validate_pdf(upload: UploadFile) -> str:
    # The submitted name is display metadata. Never use it to build an object key.
    name = (upload.filename or "").replace("\\", "/").split("/")[-1]
    if not name.strip() or "\x00" in name:
        raise HTTPException(422, "Each PDF needs a filename.")
    size = upload.file.seek(0, 2)
    if size > MAX_PDF_BYTES:
        raise HTTPException(413, "Each PDF must be 5 MB or smaller.")
    upload.file.seek(0)
    try:
        # Check the PDF structure without rendering pages or extracting CV text.
        reader = PdfReader(upload.file, strict=True, root_object_recovery_limit=0)
        if "/Root" not in reader.trailer or (
            not reader.is_encrypted and "/Pages" not in reader.root_object
        ):
            raise ValueError("Missing document catalog")
    except Exception as error:
        # Malformed documents can also raise built-in exceptions inside pypdf.
        raise HTTPException(422, "Each file must be a valid PDF.") from error
    upload.file.seek(0)
    return name


def save_uploads(
    files: list[UploadFile], job_id: uuid.UUID, user: User, db: Session
) -> list[UploadedCandidate]:
    candidates = []
    for upload in files:
        name = validate_pdf(upload)
        candidate_id = uuid.uuid4()
        candidates.append(
            Candidate(
                id=candidate_id,
                company_id=user.company_id,
                job_id=job_id,
                uploaded_by_id=user.id,
                original_filename=name,
                storage_path=f"{user.company_id}/{job_id}/{candidate_id}.pdf",
            )
        )

    return store_candidates(files, candidates, db)


def store_candidates(
    files: list[UploadFile], candidates: list[Candidate], db: Session
) -> list[UploadedCandidate]:
    """Commit validated uploads, including any applicant identity in this transaction."""
    attempted = []
    committing = False
    with open_cv_storage() as storage:
        try:
            storage.ensure_private_bucket()
            db.add_all(candidates)
            db.flush()  # Reserve keys and check all constraints before writing files.
            result = [
                UploadedCandidate.model_validate(c, from_attributes=True)
                for c in candidates
            ]
            for upload, candidate in zip(files, candidates, strict=True):
                data = upload.file.read()
                # Include this key even on a timeout: storage may have received it.
                attempted.append(candidate.storage_path)
                try:
                    storage.upload(candidate.storage_path, data)
                except httpx.HTTPStatusError as error:
                    if error.response.is_client_error:
                        # A refused write (e.g. a duplicate key) stored nothing.
                        attempted.pop()
                    raise
            committing = True
            db.commit()
            return result
        except (httpx.HTTPError, SQLAlchemyError, OSError) as error:
            db.rollback()
            if (
                committing
                and isinstance(error, DBAPIError)
                and error.connection_invalidated
            ):
                # A lost COMMIT acknowledgement can mean the rows already exist.
                logger.error(
                    "Verify CV objects after uncertain database commit: %s", attempted
                )
            elif attempted:
                try:
                    storage.remove(attempted)
                except httpx.HTTPError:
                    logger.error("Failed to clean up CV objects: %s", attempted)
            raise HTTPException(
                503, "Could not finish saving the CV upload."
            ) from error
