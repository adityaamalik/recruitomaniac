import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.accounts import clean_work_email, find_or_create_user
from app.config import settings
from app.database import DbSession
from app.models import User
from app.security import (
    CurrentUser,
    create_login_token,
    get_current_user,
    unauthorized,
)

# A router is a group of related routes.
# `prefix` is added to the start of every path here, so "/me" becomes "/auth/me".
# `tags` groups these routes under "auth" on the /docs page.
#
# Logging in takes two steps, and also creates the account the first time:
#   1. POST /auth/send-code with the work email
#   2. POST /auth/login with the email and the code, which returns a login token
router = APIRouter(prefix="/auth", tags=["auth"])


class EmailRequest(BaseModel):
    # EmailStr checks that it looks like an email, e.g. "jane@acme.de".
    email: EmailStr


class LoginRequest(BaseModel):
    email: EmailStr
    code: str = Field(max_length=10)


class CompanyOut(BaseModel):
    # from_attributes lets Pydantic read a database row (`company.name`, ...).
    model_config = ConfigDict(from_attributes=True)

    name: str
    domain: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    company: CompanyOut


class LoginResponse(BaseModel):
    token: str  # the web app sends this with every request
    user: UserOut


# POST /auth/send-code is step 1. It checks the email is a work email.
# Demo: no email is sent yet. Everyone uses the code in DEMO_LOGIN_CODE.
# status_code=204 means "it worked, and there's nothing to send back".
@router.post("/send-code", status_code=status.HTTP_204_NO_CONTENT)
def send_code(body: EmailRequest) -> None:
    clean_work_email(body.email)


# POST /auth/login is step 2. It checks the code and logs the user in.
# The first time, it also creates the user, and their company if it's new.
@router.post("/login")
def log_in(body: LoginRequest, db: DbSession) -> LoginResponse:
    email = clean_work_email(body.email)

    if body.code.strip() != settings.demo_login_code:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="That code isn't right. Please check it and try again.",
        )

    user = find_or_create_user(db, email)
    return LoginResponse(
        token=create_login_token(user.id),
        user=UserOut.model_validate(user),
    )


# GET /auth/me returns the logged-in user and their company.
# `Depends(get_current_user)` runs the login check first. If it fails, this
# function never runs and the caller gets a 401 error instead.
@router.get("/me")
def read_current_user(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    db: DbSession,
) -> UserOut:
    user = db.get(User, current_user.id)
    if user is None:
        # The token is real, but the user was deleted from the database.
        raise unauthorized("Your account no longer exists. Please log in again.")
    return UserOut.model_validate(user)
