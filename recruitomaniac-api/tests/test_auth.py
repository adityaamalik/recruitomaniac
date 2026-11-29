"""Tests for logging in (app/routes/auth.py) and login tokens (app/security.py).

Tests that use the `empty_tables` fixture need the test database (see conftest.py).
"""

import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient

from app.accounts import company_name_from_domain
from app.config import settings
from app.main import app
from app.security import ALGORITHM, create_login_token

client = TestClient(app)


def log_in(email, code="0000"):
    return client.post("/auth/login", json={"email": email, "code": code})


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


# Step 1: sending the code


def test_send_code_accepts_a_work_email():
    response = client.post("/auth/send-code", json={"email": "jane@acme.de"})

    assert response.status_code == 204


@pytest.mark.parametrize("email", ["jane@gmail.com", "Jane@GMX.de", "jane@web.de"])
def test_personal_emails_are_refused(email):
    response = client.post("/auth/send-code", json={"email": email})

    assert response.status_code == 400
    assert "work email" in response.json()["detail"]


def test_text_that_is_not_an_email_is_refused():
    response = client.post("/auth/send-code", json={"email": "jane"})

    assert response.status_code == 422


# Step 2: logging in


def test_login_creates_the_user_and_their_company(empty_tables):
    response = log_in("Jane@Acme.de")

    assert response.status_code == 200
    user = response.json()["user"]
    assert user["email"] == "jane@acme.de"  # saved in lowercase
    assert user["company"] == {"name": "Acme", "domain": "acme.de"}


def test_colleagues_join_the_same_company(empty_tables):
    jane = log_in("jane@acme.de").json()["user"]
    john = log_in("john@acme.de").json()["user"]

    assert jane["id"] != john["id"]
    assert john["company"] == jane["company"]


def test_logging_in_again_keeps_the_same_account(empty_tables):
    first = log_in("jane@acme.de").json()["user"]
    second = log_in("JANE@acme.de").json()["user"]

    assert second["id"] == first["id"]


def test_other_domains_get_their_own_company(empty_tables):
    acme = log_in("jane@acme.de").json()["user"]["company"]
    globex = log_in("hank@globex.com").json()["user"]["company"]

    assert globex == {"name": "Globex", "domain": "globex.com"}
    assert globex != acme


def test_wrong_code_is_refused():
    response = log_in("jane@acme.de", code="1234")

    assert response.status_code == 401
    assert response.json() == {
        "detail": "That code isn't right. Please check it and try again."
    }


def test_login_with_a_personal_email_is_refused():
    response = log_in("jane@gmail.com")

    assert response.status_code == 400


def test_company_name_comes_from_the_domain():
    assert company_name_from_domain("acme.de") == "Acme"
    assert company_name_from_domain("big-corp.co.uk") == "Big Corp"


# GET /auth/me


def test_me_returns_the_user_and_their_company(empty_tables):
    token = log_in("jane@acme.de").json()["token"]

    response = client.get("/auth/me", headers=bearer(token))

    assert response.status_code == 200
    assert response.json()["email"] == "jane@acme.de"
    assert response.json()["company"] == {"name": "Acme", "domain": "acme.de"}


def test_me_for_a_deleted_user_is_rejected(migrated_database):
    # A real token, but for a user who isn't in the database.
    token = create_login_token(uuid.uuid4())

    response = client.get("/auth/me", headers=bearer(token))

    assert response.status_code == 401


# Login tokens


def make_token(**changes):
    """A token like create_login_token's. Change a field, or set it to None to remove it."""
    now = datetime.now(UTC)
    claims = {"sub": str(uuid.uuid4()), "iat": now, "exp": now + timedelta(days=30)}
    claims.update(changes)
    claims = {name: value for name, value in claims.items() if value is not None}
    return jwt.encode(claims, settings.secret_key, algorithm=ALGORITHM)


def test_me_without_a_token_is_rejected():
    response = client.get("/auth/me")

    assert response.status_code == 401
    assert response.json() == {"detail": "You need to log in."}


def test_text_that_is_not_a_token_is_rejected():
    response = client.get("/auth/me", headers=bearer("hello"))

    assert response.status_code == 401


def test_login_token_lasts_30_days():
    token = create_login_token(uuid.uuid4())

    claims = jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM])
    assert claims["exp"] - claims["iat"] == 30 * 24 * 60 * 60  # in seconds


def test_expired_token_is_rejected():
    token = make_token(exp=datetime.now(UTC) - timedelta(seconds=1))

    response = client.get("/auth/me", headers=bearer(token))

    assert response.status_code == 401


def test_token_without_an_expiry_time_is_rejected():
    response = client.get("/auth/me", headers=bearer(make_token(exp=None)))

    assert response.status_code == 401


def test_token_with_a_user_id_that_is_not_an_id_is_rejected():
    response = client.get("/auth/me", headers=bearer(make_token(sub="admin")))

    assert response.status_code == 401


def test_token_signed_with_another_key_is_rejected():
    token = jwt.encode(
        {"sub": str(uuid.uuid4()), "exp": datetime.now(UTC) + timedelta(days=1)},
        "an-attackers-key-that-is-also-32-characters-long",
        algorithm=ALGORITHM,
    )

    response = client.get("/auth/me", headers=bearer(token))

    assert response.status_code == 401


def test_changed_token_is_rejected():
    # Try to change the user ID inside a real token without signing it again.
    header, _payload, signature = make_token().split(".")
    forged_payload = jwt.utils.base64url_encode(
        f'{{"sub":"{uuid.uuid4()}","exp":9999999999}}'.encode()
    ).decode()
    token = f"{header}.{forged_payload}.{signature}"

    response = client.get("/auth/me", headers=bearer(token))

    assert response.status_code == 401
