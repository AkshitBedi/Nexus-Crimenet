"""Argon2 password hashing and JWT access token utilities."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from jwt import ExpiredSignatureError, InvalidTokenError

from app.core.config import get_settings
from app.core.exceptions import AuthenticationError
from app.domain.enums import UserRole

_password_hasher = PasswordHasher()


@dataclass(frozen=True)
class TokenPayload:
    """Verified JWT identity claims.

    Authorization decisions intentionally omit JWT role claims and always load
    the authoritative role and active status from the database.
    """

    user_id: UUID
    jti: str
    expires_at: datetime


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored Argon2 hash."""
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def create_access_token(
    *,
    user_id: UUID,
    username: str | None = None,
    role: UserRole | None = None,
    expires_delta: timedelta | None = None,
) -> tuple[str, str, datetime]:
    """Create a signed JWT access token and return (token, jti, expires_at).

    `username` and `role` parameters are accepted for call-site compatibility but
    authorization always resolves authoritative identity & role from PostgreSQL.
    """
    _ = (username, role)
    settings = get_settings()
    now = datetime.now(UTC)
    delta = expires_delta or timedelta(minutes=settings.access_token_expire_minutes)
    expires_at = now + delta
    jti = str(uuid4())

    payload: dict[str, Any] = {
        "sub": str(user_id),
        "jti": jti,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return token, jti, expires_at


def decode_access_token(token: str) -> TokenPayload:
    """Validate signature and expiration of a JWT access token."""
    settings = get_settings()
    try:
        raw = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "jti", "exp", "type"]},
        )
    except ExpiredSignatureError as exc:
        raise AuthenticationError("Access token has expired") from exc
    except InvalidTokenError as exc:
        raise AuthenticationError("Invalid access token") from exc

    if raw.get("type") != "access":
        raise AuthenticationError("Invalid token type")

    try:
        user_id = UUID(str(raw["sub"]))
        exp_ts = int(raw["exp"])
    except (ValueError, KeyError) as exc:
        raise AuthenticationError("Malformed token claims") from exc

    return TokenPayload(
        user_id=user_id,
        jti=str(raw["jti"]),
        expires_at=datetime.fromtimestamp(exp_ts, tz=UTC),
    )
