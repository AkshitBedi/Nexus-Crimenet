"""Unit/SQLite tests covering production config safety, HTTP error envelopes, log redaction, readiness, and rate limiter bounds."""

import logging

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.v1 import health as health_module
from app.core.config import Settings
from app.core.logging import JsonLogFormatter
from app.core.rate_limit import LoginRateLimiter
from app.models import User
from tests.conftest import login_as


def test_production_settings_reject_weak_secret_and_wildcard_cors() -> None:
    with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
        Settings(environment="production")

    with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
        Settings(environment="production", jwt_secret_key="short-secret")

    with pytest.raises(ValueError, match="CORS_ORIGINS"):
        Settings(
            environment="production",
            jwt_secret_key="a-very-strong-unique-production-signing-secret-value",
            cors_origins=["*"],
        )

    valid = Settings(
        environment="production",
        jwt_secret_key="a-very-strong-unique-production-signing-secret-value",
        cors_origins=["https://intel.example.gov"],
    )
    assert valid.environment == "production"


def test_http_404_and_405_use_consistent_error_envelope(client: TestClient) -> None:
    not_found = client.get("/api/v1/does-not-exist")
    assert not_found.status_code == 404
    body = not_found.json()
    assert body["error"]["code"] == "HTTP_404"
    assert "request_id" in body["error"]
    assert "X-Request-ID" in not_found.headers

    method_not_allowed = client.delete("/api/v1/health")
    assert method_not_allowed.status_code == 405
    assert method_not_allowed.json()["error"]["code"] == "HTTP_405"


def test_readiness_endpoint_reports_ok_and_503(
    client: TestClient,
    monkeypatch,
) -> None:
    ok_resp = client.get("/api/v1/ready")
    assert ok_resp.status_code == 200
    assert ok_resp.json()["status"] == "ok"

    monkeypatch.setattr(
        health_module,
        "check_database_health",
        lambda _db: (False, "Database connectivity check failed"),
    )
    fail_resp = client.get("/api/v1/ready")
    assert fail_resp.status_code == 503
    assert fail_resp.json()["status"] == "degraded"


def test_json_log_formatter_redacts_secrets_and_bearer_tokens() -> None:
    formatter = JsonLogFormatter()
    record = logging.LogRecord(
        name="nexus.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Auth header Bearer eyJhbGciOiJIUzI1NiJ9.secret.sig failed",
        args=(),
        exc_info=None,
    )
    record.extra_fields = {
        "password": "my-clear-password",
        "jwt_secret_key": "top-secret-key",
        "nested": {"authorization": "Bearer abcdef.12345.xyz", "safe": "ok"},
    }
    rendered = formatter.format(record)
    assert "my-clear-password" not in rendered
    assert "top-secret-key" not in rendered
    assert "eyJhbGciOiJIUzI1NiJ9" not in rendered
    assert "abcdef.12345.xyz" not in rendered
    assert "[REDACTED]" in rendered


def test_inactive_user_rejected_for_login_and_existing_jwt(
    seeded_client: TestClient,
    db_session: Session,
    test_passwords: dict[str, str],
) -> None:
    from sqlalchemy import select

    token = login_as(seeded_client, "Analyst-007", test_passwords["Analyst-007"])
    analyst = db_session.scalar(select(User).where(User.username == "Analyst-007"))
    assert analyst is not None
    analyst.is_active = False
    db_session.commit()

    me_resp = seeded_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_resp.status_code == 401

    login_resp = seeded_client.post(
        "/api/v1/auth/login",
        json={"username": "Analyst-007", "password": test_passwords["Analyst-007"]},
    )
    assert login_resp.status_code == 401


def test_login_rate_limiter_evicts_bounded_keys() -> None:
    limiter = LoginRateLimiter(max_attempts=2, window_seconds=60, max_tracked_keys=4)
    for i in range(6):
        limiter.check_and_record_attempt(client_ip=f"10.0.0.{i}", username="user")
    assert len(limiter._attempts) <= 4


def test_database_url_normalization_and_production_guards() -> None:
    s1 = Settings(
        environment="production",
        jwt_secret_key="a-very-strong-unique-production-signing-secret-value",
        cors_origins=["https://intel.example.gov"],
        database_url="postgres://user:pass@db.example.com:5432/nexus?sslmode=require",
    )
    assert s1.database_url.startswith("postgresql+psycopg://")

    s2 = Settings(
        environment="production",
        jwt_secret_key="a-very-strong-unique-production-signing-secret-value",
        cors_origins=["https://intel.example.gov"],
        database_url="postgresql://user:pass@db.example.com:5432/nexus",
    )
    assert s2.database_url.startswith("postgresql+psycopg://")

    with pytest.raises(ValueError, match="CORS_ORIGINS"):
        Settings(
            environment="production",
            jwt_secret_key="a-very-strong-unique-production-signing-secret-value",
            cors_origins=[],
        )

    with pytest.raises(ValueError, match="SQL_ECHO"):
        Settings(
            environment="production",
            jwt_secret_key="a-very-strong-unique-production-signing-secret-value",
            cors_origins=["https://intel.example.gov"],
            sql_echo=True,
        )


def test_production_seeding_requires_explicit_env_passwords(
    db_session: Session,
    monkeypatch,
) -> None:
    from app.core.config import get_settings
    from app.db import seed as seed_module

    prod_settings = Settings(
        environment="production",
        jwt_secret_key="a-very-strong-unique-production-signing-secret-value",
        cors_origins=["https://intel.example.gov"],
    )
    monkeypatch.setattr(seed_module, "get_settings", lambda: prod_settings)
    try:
        with pytest.raises(RuntimeError, match="SEED_ADMIN_PASSWORD"):
            seed_module.seed_database(db_session)
    finally:
        get_settings.cache_clear()


def test_serverless_nullpool_and_direct_db_url(monkeypatch) -> None:
    from sqlalchemy.pool import NullPool

    from app.core.config import get_settings
    from app.db import session as session_module

    monkeypatch.setenv("VERCEL", "1")
    get_settings.cache_clear()
    try:
        s = Settings(
            environment="production",
            jwt_secret_key="a-very-strong-unique-production-signing-secret-value",
            cors_origins=["https://nexus.vercel.app"],
            database_url="postgres://user:pass@ep-pooler.neon.tech/neondb?sslmode=require",
            direct_database_url="postgresql://user:pass@ep-direct.neon.tech/neondb?sslmode=require",
        )
        assert s.db_use_null_pool is True
        assert s.database_url.startswith("postgresql+psycopg://")
        assert s.direct_database_url is not None
        assert s.direct_database_url.startswith("postgresql+psycopg://")

        monkeypatch.setattr(session_module, "get_settings", lambda: s)
        eng = session_module.create_db_engine(s.database_url)
        try:
            assert isinstance(eng.pool, NullPool)
        finally:
            eng.dispose()
    finally:
        get_settings.cache_clear()
