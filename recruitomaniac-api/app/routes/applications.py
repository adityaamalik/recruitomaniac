"""Apply to an opening without creating a recruiter login."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, ConfigDict, EmailStr, StringConstraints, ValidationError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.accounts import LoggedInUser
from app.application_autofill import application_suggestions
from app.cv_storage import open_cv_storage, read_stored_pages
from app.cv_text import CvTextError
from app.cv_uploads import store_candidates, validate_pdf
from app.database import DbSession
from app.models import Applicant, Candidate, Job, Opening
from app.preview_limits import MAX_BODY, PreviewRoute
from app.routes.openings import Question, company_opening

router = APIRouter(tags=["applications"])
preview_router = APIRouter(route_class=PreviewRoute)
ShortText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]


class Application(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: ShortText
    email: EmailStr
    phone: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            min_length=3,
            max_length=40,
            pattern=r"^\+?[0-9() .-]*[0-9][0-9() .-]*$",
        ),
    ]
    city: ShortText
    country: ShortText
    answers: dict[
        Question,
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)],
    ]

    def validate_questions(self, questions: list[str]):
        required = set(questions) - {"portfolio"}
        if self.answers.keys() - set(questions) or any(
            not self.answers.get(key) for key in required
        ):
            raise HTTPException(422, "Answer each question selected for this opening.")
        if not self.answers.get("portfolio"):
            self.answers.pop("portfolio", None)
        if "willing_to_relocate" in questions and self.answers[
            "willing_to_relocate"
        ] not in ("Yes", "No"):
            raise HTTPException(422, "Select Yes or No for relocation.")


@preview_router.post(
    "/openings/{opening_id}/application-preview",
    max_body_size=MAX_BODY,
    form_limits={"max_files": 1, "max_fields": 0},
)
def preview_application(
    opening_id: uuid.UUID, cv: UploadFile, db: DbSession, response: Response
) -> dict[str, str]:
    response.headers["Cache-Control"] = "no-store"
    questions = db.scalar(
        select(Opening.questions).where(Opening.id == opening_id, Opening.is_open)
    )
    if questions is None:
        raise HTTPException(404, "This opening is unavailable.")
    validate_pdf(cv)
    try:
        return application_suggestions(cv.file.read(), questions)
    except CvTextError:
        raise HTTPException(
            422, "Could not autofill from this PDF. Enter your details manually."
        ) from None


router.include_router(preview_router)


@router.post("/openings/{opening_id}/applications", status_code=204)
def apply(
    opening_id: uuid.UUID,
    submission_id: Annotated[uuid.UUID, Form()],
    details: Annotated[str, Form(max_length=8192)],
    cv: UploadFile,
    db: DbSession,
) -> None:
    try:
        form = Application.model_validate_json(details)
    except ValidationError:
        raise HTTPException(
            422, "Check your contact details and application answers."
        ) from None
    # Hold a shared lock while applying; closing waits for in-flight submissions.
    opening = db.scalar(
        select(Opening)
        .where(Opening.id == opening_id, Opening.is_open)
        .with_for_update(read=True)
    )
    if opening is None:
        raise HTTPException(404, "This opening is unavailable.")
    form.validate_questions(opening.questions)
    filename = validate_pdf(cv)
    email = str(form.email).lower()
    db.execute(
        insert(Applicant)
        .values(email=email)
        .on_conflict_do_nothing(index_elements=[Applicant.email])
    )
    applicant = db.scalars(
        select(Applicant).where(Applicant.email == email).with_for_update()
    ).one()
    # The browser retains this random ID across retries. Replay returns no personal data.
    existing = db.get(Candidate, submission_id)
    if existing is not None:
        if existing.opening_id == opening.id and existing.applicant_id == applicant.id:
            return
        raise HTTPException(409, "Start a new application and try again.")
    company_id = db.scalars(
        select(Job.company_id).where(Job.id == opening.job_id)
    ).one()
    candidate = Candidate(
        id=submission_id,
        company_id=company_id,
        job_id=opening.job_id,
        opening_id=opening.id,
        applicant_id=applicant.id,
        application=form.model_dump(mode="json"),
        original_filename=filename,
        storage_path=f"{company_id}/{opening.job_id}/{submission_id}.pdf",
    )
    store_candidates([cv], [candidate], db)


class ReceivedApplication(Application):
    candidate_id: uuid.UUID
    original_filename: str


@router.get("/recruiter/openings/{opening_id}/applications")
def received(
    opening_id: uuid.UUID, user: LoggedInUser, db: DbSession
) -> list[ReceivedApplication]:
    company_opening(db, opening_id, user.company_id)
    rows = db.execute(
        select(Candidate.id, Candidate.original_filename, Candidate.application)
        .where(Candidate.opening_id == opening_id)
        .order_by(Candidate.created_at.desc())
    )
    return [
        ReceivedApplication(candidate_id=id_, original_filename=name, **application)
        for id_, name, application in rows
    ]


def company_cv_path(candidate_id: uuid.UUID, user: LoggedInUser, db: DbSession) -> str:
    path = db.scalar(
        select(Candidate.storage_path).where(
            Candidate.id == candidate_id, Candidate.company_id == user.company_id
        )
    )
    if path is None:
        raise HTTPException(404, "CV not found.")
    return path


@router.get("/recruiter/candidates/{candidate_id}/cv")
def view_cv(
    candidate_id: uuid.UUID, user: LoggedInUser, db: DbSession, response: Response
) -> dict[str, str]:
    path = company_cv_path(candidate_id, user, db)
    # The link is a temporary credential. Mint it only after checking ownership.
    response.headers["Cache-Control"] = "private, no-store"
    with open_cv_storage() as storage:
        return {"url": storage.signed_cv_url(path)}


@router.get("/recruiter/candidates/{candidate_id}/cv/text")
def read_cv_text(
    candidate_id: uuid.UUID, user: LoggedInUser, db: DbSession, response: Response
) -> dict[str, list[str]]:
    path = company_cv_path(candidate_id, user, db)
    try:
        pages = read_stored_pages(path)
    except CvTextError as error:
        raise HTTPException(422, str(error)) from None
    response.headers["Cache-Control"] = "private, no-store"
    return {"pages": pages}
