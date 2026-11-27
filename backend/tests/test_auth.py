"""Authentication, Argon2 hashing, JWT validation, and revocation tests."""

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.domain.enums import UserRole
from app.models.user import User
from tests.conftest import login_as


def test_valid_login_and_me_profile_hides_password_hash(
    seeded_client: TestClient,
    test_passwords: dict[str, str],
) -> None:
    login_resp = seeded_client.post(
        "/api/v1/auth/login",
        json={"username": "Analyst-007", "password": test_passwords["Analyst-007"]},
    )
    assert login_resp.status_code == 200
    body = login_resp.json()
    assert body["token_type"] == "bearer"
    assert "access_token" in body
    assert "password_hash" not in body["user"]
    assert body["user"]["username"] == "Analyst-007"
    assert body["user"]["role"] == "ANALYST"

    me_resp = seeded_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )
    assert me_resp.status_code == 200
    me_body = me_resp.json()
    assert me_body["username"] == "Analyst-007"
    assert "password_hash" not in me_body


def test_password_stored_as_argon2_never_plaintext(
    seeded_client: TestClient,
    db_session: Session,
    test_passwords: dict[str, str],
) -> None:
    user = db_session.scalar(select(User).where(User.username == "Analyst-007"))
    assert user is not None
    assert user.password_hash.startswith("$argon2")
    assert test_passwords["Analyst-007"] not in user.password_hash


def test_invalid_password_and_unknown_account_return_401(seeded_client: TestClient) -> None:
    bad_pw = seeded_client.post(
        "/api/v1/auth/login",
        json={"username": "Analyst-007", "password": "wrong-password"},
    )
    assert bad_pw.status_code == 401
    assert bad_pw.json()["error"]["code"] == "AUTHENTICATION_FAILED"

    unknown = seeded_client.post(
        "/api/v1/auth/login",
        json={"username": "NoSuchUser", "password": "any-password"},
    )
    assert unknown.status_code == 401
    assert unknown.json()["error"]["code"] == "AUTHENTICATION_FAILED"


def test_expired_invalid_and_missing_tokens_return_401(
    seeded_client: TestClient,
    db_session: Session,
) -> None:
    user = db_session.scalar(select(User).where(User.username == "Analyst-007"))
    assert user is not None

    expired_token, _, _ = create_access_token(
        user_id=user.id,
        username=user.username,
        role=UserRole.ANALYST,
        expires_delta=timedelta(seconds=-10),
    )

    assert seeded_client.get("/api/v1/auth/me").status_code == 401
    assert (
        seeded_client.get(
            "/api/v1/auth/me",
            headers={"Authorization": "Bearer not.a.valid.jwt"},
        ).status_code
        == 401
    )
    assert (
        seeded_client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {expired_token}"},
        ).status_code
        == 401
    )


def test_logout_revokes_token(
    seeded_client: TestClient,
    test_passwords: dict[str, str],
) -> None:
    token = login_as(seeded_client, "Analyst-007", test_passwords["Analyst-007"])
    headers = {"Authorization": f"Bearer {token}"}

    assert seeded_client.get("/api/v1/auth/me", headers=headers).status_code == 200

    logout_resp = seeded_client.post("/api/v1/auth/logout", headers=headers)
    assert logout_resp.status_code == 200

    # Subsequent calls with the revoked JWT must fail with 401
    assert seeded_client.get("/api/v1/auth/me", headers=headers).status_code == 401


def test_public_registration_is_disabled(seeded_client: TestClient) -> None:
    resp = seeded_client.post(
        "/api/v1/auth/register",
        json={"username": "attacker", "password": "Password123!"},
    )
    assert resp.status_code in (404, 405)
