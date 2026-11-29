"""Login tokens: made when someone logs in, and checked on every request.

After logging in (see app/routes/auth.py), the web app gets a token and sends it
with every request in this header:

    Authorization: Bearer <token>

The token is a JWT: a short piece of text that says who the user is and when the
login expires. It is signed with SECRET_KEY, so nobody can make or change one
without that key.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ValidationError

from app.config import settings

# How long a login lasts. After that, the user enters a code again.
LOGIN_DURATION = timedelta(days=30)

# HS256 signs and checks tokens with the same secret key.
ALGORITHM = "HS256"

# Reads the "Authorization: Bearer ..." header. It also adds an "Authorize"
# button to the /docs page, where you can paste a token to try protected routes.
# auto_error=False lets us send our own error message when the header is missing.
bearer_scheme = HTTPBearer(auto_error=False)


class CurrentUser(BaseModel):
    """The logged-in user, taken from their token."""

    id: uuid.UUID  # the user's ID in our `users` table (the token's "sub" field)


def create_login_token(user_id: uuid.UUID) -> str:
    """Make a token that keeps the user logged in for LOGIN_DURATION."""
    now = datetime.now(UTC)
    claims = {
        "sub": str(user_id),  # "subject": who the token is for
        "iat": now,  # "issued at"
        "exp": now + LOGIN_DURATION,  # "expires": checked by jwt.decode below
    }
    return jwt.encode(claims, settings.secret_key, algorithm=ALGORITHM)


def unauthorized(message: str) -> HTTPException:
    """A 401 error, which tells the web app the user needs to log in."""
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=message,
        # The standard way to tell the caller "send a Bearer token".
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> CurrentUser:
    """Return the logged-in user, or stop the request with an error.

    Use it in a route to require a login:

        def my_route(user: Annotated[CurrentUser, Depends(get_current_user)]):
    """
    if credentials is None:
        raise unauthorized("You need to log in.")

    try:
        # Fails if the token is fake, changed, expired, or missing "exp" or "sub".
        claims = jwt.decode(
            credentials.credentials,
            settings.secret_key,
            algorithms=[ALGORITHM],
            options={"require": ["exp", "sub"]},
        )
        return CurrentUser(id=claims["sub"])
    except (jwt.PyJWTError, ValidationError):  # ValidationError: "sub" isn't an ID
        raise unauthorized("Your login is invalid or has expired. Please log in again.")
